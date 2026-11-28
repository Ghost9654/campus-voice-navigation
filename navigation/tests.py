"""Run with: python manage.py test"""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from .models import Edge, Node, Place
from .services import NoRouteError, describe_route, find_route


class RouteTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.entrance = Node.objects.get(qr_code="entrance")

    def steps_to(self, place_name, accessible=False):
        place = Place.objects.get(name=place_name)
        path = find_route(self.entrance, place.node, accessible_only=accessible)
        return describe_route(path, place.name)

    def test_library_route(self):
        steps = self.steps_to("Номын сан")
        self.assertEqual([s["direction"] for s in steps], ["straight", "left", "arrive"])
        self.assertEqual(steps[0]["text"], "20 метр яв.")
        self.assertEqual(steps[1]["text"], "Зүүн тийш эргээд 30 метр яв.")

    def test_lab_route_turns_right_then_left(self):
        directions = [s["direction"] for s in self.steps_to("Компьютерийн лаб 3")]
        self.assertEqual(directions, ["right", "left", "arrive"])

    def test_stairs_route_to_room_204(self):
        steps = self.steps_to("204 тоот")
        self.assertEqual([s["direction"] for s in steps], ["straight", "up", "right", "arrive"])
        self.assertEqual(steps[1]["text"], "Шатаар 2-р давхарт гар.")

    def test_accessible_route_uses_the_lift(self):
        texts = " ".join(s["text"] for s in self.steps_to("Деканы өрөө", accessible=True))
        self.assertIn("Лифтээр", texts)
        self.assertNotIn("Шатаар", texts)

    def test_basement_by_stairs(self):
        steps = self.steps_to("Хоолны газар")
        self.assertEqual(steps[1]["text"], "Шатаар зоорийн давхарт буу.")

    def test_closed_corridor_blocks_route(self):
        Edge.objects.filter(start__name="Лавлах ширээ", end__name="Номын сан").update(is_open=False)
        with self.assertRaises(NoRouteError):
            self.steps_to("Номын сан")


class ApiTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)

    def test_route_endpoint(self):
        place_id = Place.objects.get(name="Номын сан").id
        data = self.client.get(f"/api/route/?from=entrance&to={place_id}").json()
        self.assertEqual(data["to"], "Номын сан")
        self.assertEqual(data["total_distance"], 50)

    def test_search_endpoint(self):
        data = self.client.get("/api/places/?q=204").json()
        self.assertEqual([p["name"] for p in data["places"]], ["204 тоот"])

    def test_unknown_start_gives_404(self):
        place_id = Place.objects.first().id
        self.assertEqual(self.client.get(f"/api/route/?from=nowhere&to={place_id}").status_code, 404)

    def test_missing_start_gives_400(self):
        self.assertEqual(self.client.get("/api/route/?to=1").status_code, 400)

    def test_checkpoint_endpoint(self):
        data = self.client.get("/api/checkpoint/?code=stairs-2").json()
        self.assertEqual(data, {"name": "Гол шат", "floor": 2})
        self.assertEqual(self.client.get("/api/checkpoint/?code=nope").status_code, 404)

    def test_home_page_is_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("ЗамХоолой", response.content.decode())


class QrSheetTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        staff = get_user_model().objects.create_user("admin", password="x", is_staff=True)
        self.client.force_login(staff)

    def test_visitors_cannot_open_the_sheet(self):
        self.client.logout()
        self.assertEqual(self.client.get("/qr/").status_code, 302)   # sent to the login page

    def test_sheet_has_a_card_per_checkpoint(self):
        page = self.client.get("/qr/?base=http://192.168.1.5:8000").content.decode()
        self.assertEqual(page.count("<article"), Node.objects.filter(qr_code__isnull=False).count())
        self.assertIn("http://192.168.1.5:8000/?from=stairs-1", page)
        self.assertNotIn("зөвхөн таны компьютер", page)            # no warning for a LAN address

    def test_localhost_address_shows_a_warning(self):
        page = self.client.get("/qr/?base=http://127.0.0.1:8000").content.decode()
        self.assertIn("зөвхөн таны компьютер", page)

    def test_single_code_filter(self):
        page = self.client.get("/qr/?code=entrance&base=http://x.test").content.decode()
        self.assertEqual(page.count("<article"), 1)


# ---------- Spoken clips ----------
import tempfile
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlparse

from django.test import override_settings

from . import speech as speech_module


class SpeechTests(TestCase):
    """The real voice services need internet, so these tests use a fake one."""

    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.cache = tempfile.TemporaryDirectory()
        self.addCleanup(self.cache.cleanup)
        self.settings = override_settings(AUDIO_CACHE_DIR=self.cache.name, TTS_PROVIDER="edge")
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        self.fake = mock.Mock(return_value=b"fake-mp3-bytes")
        patcher = mock.patch.dict(speech_module.PROVIDERS, {"edge": self.fake})
        patcher.start()
        self.addCleanup(patcher.stop)

    def first_audio_link(self):
        place_id = Place.objects.get(name="Номын сан").id
        return self.client.get(f"/api/route/?from=entrance&to={place_id}").json()["steps"][0]["audio"]

    def test_route_steps_carry_audio_links(self):
        self.assertTrue(self.first_audio_link().startswith("/api/speech/?"))

    def test_audio_is_made_once_then_reused(self):
        link = self.first_audio_link()
        first = self.client.get(link)
        second = self.client.get(link)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first["Content-Type"], "audio/mpeg")
        self.assertEqual(self.fake.call_count, 1)

    def test_tampered_link_is_refused(self):
        # Keep a real signature but change the sentence it belongs to.
        signature = parse_qs(urlparse(self.first_audio_link()).query)["sig"][0]
        forged = "/api/speech/?" + urlencode({"text": "Өөр өгүүлбэр.", "sig": signature})
        self.assertEqual(self.client.get(forged).status_code, 403)
        self.assertEqual(self.client.get("/api/speech/?text=hello&sig=abc").status_code, 403)
        self.assertEqual(self.fake.call_count, 0)

    def test_service_failure_gives_503(self):
        self.fake.side_effect = speech_module.SpeechUnavailable("no internet")
        self.assertEqual(self.client.get(self.first_audio_link()).status_code, 503)

    @override_settings(TTS_PROVIDER="none")
    def test_speech_can_be_switched_off(self):
        place_id = Place.objects.get(name="Номын сан").id
        step = self.client.get(f"/api/route/?from=entrance&to={place_id}").json()["steps"][0]
        self.assertNotIn("audio", step)

    def test_generate_audio_command_skips_existing_clips(self):
        call_command("generate_audio", verbosity=0)
        made = self.fake.call_count
        self.assertGreater(made, 5)
        call_command("generate_audio", verbosity=0)
        self.assertEqual(self.fake.call_count, made)    # the second run made nothing new


# ---------- Other voice services and own recordings ----------
import base64
import json


class FakeWebResponse:
    """Stands in for the reply of a web request."""
    def __init__(self, data): self.data = data
    def read(self): return self.data
    def __enter__(self): return self
    def __exit__(self, *args): return False


class VoiceServiceTests(TestCase):
    @override_settings(NARAKEET_API_KEY="secret", NARAKEET_VOICE="ankhmaa", NARAKEET_SPEED="1.0")
    def test_narakeet_request_is_built_correctly(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeWebResponse(b"mp3-bytes")) as opened:
            audio = speech_module._narakeet("38 метр яв.")
        request = opened.call_args[0][0]
        self.assertEqual(audio, b"mp3-bytes")
        self.assertIn("api.narakeet.com/text-to-speech/mp3?voice=ankhmaa", request.full_url)
        self.assertEqual(request.get_header("X-api-key"), "secret")
        self.assertEqual(request.data.decode("utf-8"), "38 метр яв.")

    @override_settings(NARAKEET_API_KEY="")
    def test_narakeet_without_key_explains_itself(self):
        with self.assertRaises(speech_module.SpeechUnavailable):
            speech_module._narakeet("hello")

    @override_settings(GOOGLE_TTS_MODEL="gemini-2.5-flash-tts", GOOGLE_TTS_VOICE="Kore", GOOGLE_TTS_PROMPT="Speak slowly.")
    def test_google_request_is_built_correctly(self):
        reply = json.dumps({"audioContent": base64.b64encode(b"google-mp3").decode()}).encode()
        with mock.patch.object(speech_module, "_google_token", return_value=("tok", "my-project")), \
             mock.patch("urllib.request.urlopen", return_value=FakeWebResponse(reply)) as opened:
            audio = speech_module._google("Та хүрлээ.")
        request = opened.call_args[0][0]
        body = json.loads(request.data)
        self.assertEqual(audio, b"google-mp3")
        self.assertEqual(request.full_url, "https://texttospeech.googleapis.com/v1/text:synthesize")
        self.assertEqual(request.get_header("Authorization"), "Bearer tok")
        self.assertEqual(request.get_header("X-goog-user-project"), "my-project")
        self.assertEqual(body["voice"], {"languageCode": "mn-MN", "name": "Kore", "modelName": "gemini-2.5-flash-tts"})
        self.assertEqual(body["input"], {"text": "Та хүрлээ.", "prompt": "Speak slowly."})
        self.assertEqual(body["audioConfig"], {"audioEncoding": "MP3"})

    def test_google_failure_becomes_a_clear_message(self):
        with mock.patch.object(speech_module, "_google_token", return_value=("tok", "p")), \
             mock.patch("urllib.request.urlopen", side_effect=OSError("no internet")):
            with self.assertRaises(speech_module.SpeechUnavailable) as caught:
                speech_module._google("hello")
        self.assertIn("no internet", str(caught.exception))

    def test_each_voice_gets_its_own_clips(self):
        with override_settings(TTS_PROVIDER="edge", TTS_VOICE="a"):
            first = speech_module.cache_file("Сайн уу")
        with override_settings(TTS_PROVIDER="google"):
            second = speech_module.cache_file("Сайн уу")
        self.assertNotEqual(first, second)


class OwnRecordingTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.cache, self.recordings = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(self.cache.cleanup)
        self.addCleanup(self.recordings.cleanup)
        from pathlib import Path
        self.settings = override_settings(AUDIO_CACHE_DIR=Path(self.cache.name), RECORDINGS_DIR=Path(self.recordings.name),
                                          TTS_PROVIDER="recorded")
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        self.script = Path(self.recordings.name)

    def read_script(self):
        import csv
        with open(self.script / "script.csv", encoding="utf-8-sig", newline="") as handle:
            return {row["number"]: row["sentence"] for row in csv.DictReader(handle)}

    def test_script_numbers_stay_the_same_when_rooms_are_added(self):
        call_command("recording_script", verbosity=0)
        before = self.read_script()
        self.assertIn("001", before)
        Place.objects.create(name="Шинэ өрөө", node=Node.objects.get(name="Номын сан"))
        call_command("recording_script", verbosity=0)
        after = self.read_script()
        self.assertTrue(all(after[number] == sentence for number, sentence in before.items()))
        self.assertGreater(len(after), len(before))

    def test_imported_recordings_are_served(self):
        call_command("recording_script", verbosity=0)
        (self.script / "001.mp3").write_bytes(b"voice-one")
        (self.script / "002.m4a").write_bytes(b"voice-two")
        call_command("import_recordings", verbosity=0)
        sentences = self.read_script()
        one = self.client.get(speech_module.audio_url(sentences["001"]))
        two = self.client.get(speech_module.audio_url(sentences["002"]))
        self.assertEqual((one.status_code, one["Content-Type"]), (200, "audio/mpeg"))
        self.assertEqual((two.status_code, two["Content-Type"]), (200, "audio/mp4"))
        self.assertEqual(b"".join(one.streaming_content), b"voice-one")

    def test_sentence_without_recording_gives_503(self):
        call_command("recording_script", verbosity=0)
        sentences = self.read_script()
        self.assertEqual(self.client.get(speech_module.audio_url(sentences["001"])).status_code, 503)


class GttsTests(TestCase):
    def fake_gtts_module(self, writes=b"gtts-mp3", error=None):
        calls = {}
        class FakeGTTS:
            def __init__(self, **options): calls.update(options)
            def write_to_fp(self, fp):
                if error: raise error
                fp.write(writes)
        return type("module", (), {"gTTS": FakeGTTS}), calls

    @override_settings(GTTS_LANG="mn", GTTS_SLOW=True)
    def test_gtts_asks_for_mongolian_without_the_language_check(self):
        import sys
        module, calls = self.fake_gtts_module()
        with mock.patch.dict(sys.modules, {"gtts": module}):
            audio = speech_module._gtts("Та хүрлээ.")
        self.assertEqual(audio, b"gtts-mp3")
        self.assertEqual(calls, {"text": "Та хүрлээ.", "lang": "mn", "slow": True, "lang_check": False})

    def test_gtts_failure_is_reported_clearly(self):
        import sys
        module, _ = self.fake_gtts_module(error=RuntimeError("no Mongolian voice"))
        with mock.patch.dict(sys.modules, {"gtts": module}):
            with self.assertRaises(speech_module.SpeechUnavailable) as caught:
                speech_module._gtts("hello")
        self.assertIn("no Mongolian voice", str(caught.exception))


class GoogleSetupHelpTests(TestCase):
    def test_hints_name_the_likely_fix(self):
        hint = speech_module._google_hint
        self.assertIn("Cloud Text-to-Speech API", hint(403, "SERVICE_DISABLED: API has not been used"))
        self.assertIn("Billing", hint(403, "This API method requires billing to be enabled"))
        self.assertIn("Vertex AI User", hint(403, "PERMISSION_DENIED aiplatform.endpoints.predict"))
        self.assertIn("Preview", hint(400, "voice not found"))
        self.assertIn("GOOGLE_TTS_MODEL", hint(404, "model not found"))

    def test_http_failure_message_includes_the_hint(self):
        import io, urllib.error
        failure = urllib.error.HTTPError("https://x", 403, "Forbidden", {}, io.BytesIO(b'{"error": "SERVICE_DISABLED"}'))
        with mock.patch.object(speech_module, "_google_token", return_value=("tok", "p")), \
             mock.patch("urllib.request.urlopen", side_effect=failure):
            with self.assertRaises(speech_module.SpeechUnavailable) as caught:
                speech_module._google("hello")
        self.assertIn("Cloud Text-to-Speech API", str(caught.exception))

    def test_missing_project_is_explained(self):
        with mock.patch.object(speech_module, "_google_token", return_value=("tok", None)):
            with self.assertRaises(speech_module.SpeechUnavailable) as caught:
                speech_module._google("hello")
        self.assertIn("GOOGLE_CLOUD_PROJECT", str(caught.exception))


class EnvFileTests(TestCase):
    def test_settings_file_is_read_but_real_variables_win(self):
        import os
        from pathlib import Path
        from config.env import load_env
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "local.env"
            file.write_text('# comment\nDEMO_ONE=C:\\keys\\a.json\nDEMO_TWO="quoted"\nDEMO_THREE=from file\n', encoding="utf-8")
            os.environ["DEMO_THREE"] = "from terminal"
            self.addCleanup(lambda: [os.environ.pop(name, None) for name in ("DEMO_ONE", "DEMO_TWO", "DEMO_THREE")])
            load_env(file)
        self.assertEqual(os.environ["DEMO_ONE"], "C:\\keys\\a.json")
        self.assertEqual(os.environ["DEMO_TWO"], "quoted")
        self.assertEqual(os.environ["DEMO_THREE"], "from terminal")
