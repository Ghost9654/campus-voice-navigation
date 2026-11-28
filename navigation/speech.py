"""
Turns a sentence into Mongolian speech (an mp3 file).

A clip is made only once: the first time a sentence is needed it is generated and saved
in AUDIO_CACHE_DIR, and every later request just reuses the saved file.

To add another speech service, write a function that takes text and returns mp3 bytes,
then add it to PROVIDERS below.
"""
import asyncio
import base64
import hashlib
import io
import json
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils.crypto import constant_time_compare, salted_hmac


class SpeechUnavailable(Exception):
    """Raised when a voice clip cannot be made (service missing, no internet, no key...)."""


# ---------- Providers ----------
def _edge(text):
    """Free Microsoft Edge voices, via the edge-tts package."""
    try:
        import edge_tts
    except ImportError:
        raise SpeechUnavailable("edge-tts is not installed. Run:  py -m pip install edge-tts")

    async def download():
        parts = []
        async for chunk in edge_tts.Communicate(text, settings.TTS_VOICE).stream():
            if chunk["type"] == "audio":
                parts.append(chunk["data"])
        return b"".join(parts)

    try:
        audio = asyncio.run(download())
    except Exception as problem:   # no internet, service blocked, voice name wrong...
        raise SpeechUnavailable(f"edge-tts failed: {problem}")
    if not audio:
        raise SpeechUnavailable("edge-tts returned no audio. Check the TTS_VOICE name.")
    return audio


def _azure(text):
    """Microsoft Azure Speech (official service)."""
    key, region = settings.AZURE_SPEECH_KEY, settings.AZURE_SPEECH_REGION
    if not key or not region:
        raise SpeechUnavailable("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION first.")
    ssml = (f"<speak version='1.0' xml:lang='mn-MN'>"
            f"<voice name='{settings.TTS_VOICE}'>{escape(text)}</voice></speak>")
    request = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode("utf-8"),
        headers={
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
            "User-Agent": "zamhooloi",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read()
    except Exception as problem:
        raise SpeechUnavailable(f"Azure Speech failed: {problem}")


_google_credentials = None   # kept between requests so we don't log in every time
_google_project = None


def _google_token():
    """Log in to Google with the service-account key. Returns (access token, project id)."""
    global _google_credentials, _google_project
    try:
        import google.auth
        from google.auth.transport.requests import Request
    except ImportError:
        raise SpeechUnavailable("Google login tools are missing. Run:  py -m pip install google-auth requests")
    try:
        if _google_credentials is None:
            _google_credentials, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            _google_project = settings.GOOGLE_CLOUD_PROJECT or project
        if not _google_credentials.valid:
            _google_credentials.refresh(Request())
    except Exception as problem:
        raise SpeechUnavailable(
            f"Google login failed: {problem}. Set GOOGLE_APPLICATION_CREDENTIALS to the path of your service-account .json key.")
    return _google_credentials.token, _google_project


def _http_error_text(problem):
    """Readable text for a failed web request, including what the server said."""
    if isinstance(problem, urllib.error.HTTPError):
        try:
            return f"HTTP {problem.code}: {problem.read().decode('utf-8', 'replace')[:400]}"
        except Exception:
            return f"HTTP {problem.code}"
    return str(problem)


def _google_hint(status, detail):
    """Plain advice for the most common ways the first Google request fails."""
    text = detail.lower()
    if status == 401:
        return "Google did not accept the login. Check the key file, or run: gcloud auth application-default login"
    if status == 403:
        if "service_disabled" in text or "has not been used" in text or "is disabled" in text:
            return "Turn on the 'Cloud Text-to-Speech API' for this project (APIs & Services > Library)."
        if "billing" in text:
            return "Billing is not enabled for this project. Link a billing account in the Google Cloud console."
        return "Give the account the role 'Vertex AI User' (roles/aiplatform.user) on this project."
    if status == 404:
        return "Google does not know this model. Check GOOGLE_TTS_MODEL."
    if status == 400:
        return ("Google rejected the voice, language or model. Mongolian is a Preview language: "
                "try GOOGLE_TTS_MODEL=gemini-2.5-pro-tts or gemini-3.1-flash-tts-preview.")
    if status == 429:
        return "Quota or rate limit reached. Wait a little and try again."
    return "See the message above."


def _google(text):
    """Google Gemini-TTS through the Cloud Text-to-Speech REST API."""
    token, project = _google_token()
    if not project:
        raise SpeechUnavailable("Set GOOGLE_CLOUD_PROJECT to your Google Cloud project id.")
    speech_input = {"text": text}
    if settings.GOOGLE_TTS_PROMPT:
        speech_input["prompt"] = settings.GOOGLE_TTS_PROMPT   # style instruction, not read aloud
    body = {
        "input": speech_input,
        "voice": {"languageCode": "mn-MN", "name": settings.GOOGLE_TTS_VOICE, "modelName": settings.GOOGLE_TTS_MODEL},
        "audioConfig": {"audioEncoding": "MP3"},
    }
    request = urllib.request.Request(
        "https://texttospeech.googleapis.com/v1/text:synthesize",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "x-goog-user-project": project, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            audio = base64.b64decode(json.loads(response.read())["audioContent"])
    except Exception as problem:
        detail = _http_error_text(problem)
        if isinstance(problem, urllib.error.HTTPError):
            detail += f"\n>> {_google_hint(problem.code, detail)}"
        raise SpeechUnavailable(f"Google Text-to-Speech failed: {detail}")
    return audio


def _narakeet(text):
    """Narakeet's Mongolian voices (short-content API, up to 1 KB of text)."""
    if not settings.NARAKEET_API_KEY:
        raise SpeechUnavailable("Set NARAKEET_API_KEY first.")
    query = urlencode({"voice": settings.NARAKEET_VOICE, "voice-speed": settings.NARAKEET_SPEED})
    request = urllib.request.Request(
        f"https://api.narakeet.com/text-to-speech/mp3?{query}",
        data=text.encode("utf-8"),
        headers={"x-api-key": settings.NARAKEET_API_KEY, "Content-Type": "text/plain", "Accept": "application/octet-stream"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except Exception as problem:
        raise SpeechUnavailable(f"Narakeet failed: {_http_error_text(problem)}")


def _gtts(text):
    """gTTS = the voice behind Google Translate. Its list of languages does NOT include Mongolian,
    so we switch its language check off and let Google decide: if Google has no Mongolian voice the
    request fails and this raises a clear error instead of playing a wrong-language voice."""
    try:
        from gtts import gTTS
    except ImportError:
        raise SpeechUnavailable("gTTS is not installed. Run:  py -m pip install gTTS")
    buffer = io.BytesIO()
    try:
        gTTS(text=text, lang=settings.GTTS_LANG, slow=settings.GTTS_SLOW, lang_check=False).write_to_fp(buffer)
    except Exception as problem:
        raise SpeechUnavailable(f"gTTS failed for language '{settings.GTTS_LANG}': {problem}")
    audio = buffer.getvalue()
    if not audio:
        raise SpeechUnavailable("gTTS returned no audio.")
    return audio


def _recorded(text):
    """Own-voice mode: clips are imported ahead of time (manage.py import_recordings), never made here."""
    raise SpeechUnavailable(f"No recording for this sentence yet: {text}")


PROVIDERS = {"edge": _edge, "azure": _azure, "google": _google, "narakeet": _narakeet, "gtts": _gtts, "recorded": _recorded}


# ---------- Saved clips ----------
AUDIO_TYPES = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav", ".ogg": "audio/ogg", ".webm": "audio/webm"}


def voice_id():
    """Names the current voice. It is part of every clip's file name, so changing the
    voice (or provider) makes fresh clips instead of reusing the old voice's recordings."""
    provider = settings.TTS_PROVIDER
    if provider == "google":
        return f"google|{settings.GOOGLE_TTS_MODEL}|{settings.GOOGLE_TTS_VOICE}|{settings.GOOGLE_TTS_PROMPT}"
    if provider == "narakeet":
        return f"narakeet|{settings.NARAKEET_VOICE}|{settings.NARAKEET_SPEED}"
    if provider == "gtts":
        return f"gtts|{settings.GTTS_LANG}|{settings.GTTS_SLOW}"
    if provider == "recorded":
        return "recorded"
    return settings.TTS_VOICE            # edge and azure


def cache_key(text, voice=None):
    return hashlib.sha256(f"{voice or voice_id()}|{text}".encode("utf-8")).hexdigest()[:32]


def cache_file(text, voice=None):
    """The saved clip for this sentence if there is one (any audio type), otherwise
    the path where a new .mp3 would be saved."""
    folder, key = Path(settings.AUDIO_CACHE_DIR), cache_key(text, voice)
    for extension in AUDIO_TYPES:
        if (folder / f"{key}{extension}").exists():
            return folder / f"{key}{extension}"
    return folder / f"{key}.mp3"


def get_audio(text):
    """Return the path of the mp3 for this sentence, making it first if needed."""
    path = cache_file(text)
    if path.exists():
        return path
    provider = PROVIDERS.get(settings.TTS_PROVIDER)
    if provider is None:
        raise SpeechUnavailable("Server speech is turned off (TTS_PROVIDER).")
    audio = provider(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")   # write fully, then rename,
    temporary.write_bytes(audio)                                        # so nobody reads half a file
    temporary.replace(path)
    return path


# ---------- Links ----------
# Each clip link carries a signature, so the speech address can only be used for
# sentences that the route finder produced, not for any text a stranger types in.
def sign(text):
    return salted_hmac("navigation.speech", text).hexdigest()[:24]


def is_valid_signature(text, signature):
    return constant_time_compare(sign(text), signature)


def audio_url(text):
    """The link the website plays for this sentence, or None when server speech is off."""
    if settings.TTS_PROVIDER not in PROVIDERS:
        return None
    return "/api/speech/?" + urlencode({"text": text, "sig": sign(text)})
