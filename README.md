<<<<<<< HEAD
# ЗамХоолой backend (Django + SQLite)

Stores the university map as a graph, finds routes, and turns them into spoken steps.

## Run it
```
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser      # login for the admin panel
python manage.py seed_demo            # optional: sample building
python manage.py runserver
```
- Admin panel (edit the map): http://127.0.0.1:8000/admin/
- Search places:  http://127.0.0.1:8000/api/places/?q=204
- Get a route:    http://127.0.0.1:8000/api/route/?from=entrance&to=1
  (add `&accessible=1` to avoid stairs)

Run the tests: `python manage.py test`

## Adding a voice later
The website works without any voice: it shows each step as text (and uses the device's voice only if
that voice is Mongolian). Nothing has to be redone when you choose a voice later: set `TTS_PROVIDER`
(see the next section) and run `py manage.py generate_audio`. You can change provider or voice any
time; clips are kept per voice, so switching back and forth never loses anything.

## Voice (Mongolian speech)
The server makes a Mongolian recording of each sentence and the website plays it, so every phone
sounds the same and does not need a Mongolian voice installed. Choose the voice source with the
`TTS_PROVIDER` setting. Settings are environment variables; in a Windows terminal use
`set NAME=value` (it lasts only for that terminal window).

| TTS_PROVIDER | What it is | Needs |
|---|---|---|
| `google`   | Google Gemini-TTS (Mongolian is a *Preview* language) | Google Cloud project with billing, service-account key |
| `narakeet` | Narakeet Mongolian voices | `NARAKEET_API_KEY` (API access is paid) |
| `recorded` | Your own voice, recorded by you | Nothing online |
| `edge`     | Free Microsoft Edge voices (unofficial; testing only) | `py -m pip install edge-tts` |
| `gtts`     | gTTS, the Google Translate voice. **Mongolian is not in its official language list**; this option tries anyway and reports a clear error if Google refuses | `gTTS` (in requirements.txt) |
| `azure`    | Microsoft Azure Speech (official) | `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` |

Always listen to one clip before generating everything:
```
py manage.py generate_audio --check "Баруун тийш эргээд 28 метр яв."   # prints the file to open
py manage.py generate_audio                                            # all sentences of all routes
```
Clips are saved in `audio_cache/` and made only once. Run `generate_audio` again after adding rooms.
Changing the provider or voice makes fresh clips (old ones are kept but not used).

### Google (Gemini-TTS)
Mongolian (`mn-MN`) is a **Preview** language in Google's Gemini-TTS, so it is "as is" and may change.
1. In the Google Cloud console create a project and turn on **billing** (Google says you are only
   charged after the free quota; see its pricing page). Search for **Cloud Text-to-Speech API** and
   click **Enable**.
2. Create a **service account**, give it the role **Vertex AI User**, and download a **JSON key**.
   Save the key somewhere OUTSIDE this folder (for example `C:\keys\my-key.json`). It is a password:
   never share, upload or zip it.
   (If your account does not allow keys, install the gcloud tool, run
   `gcloud auth application-default login`, and skip `GOOGLE_APPLICATION_CREDENTIALS`.)
3. In this folder, in the terminal:
```
py -m pip install -r requirements.txt
py -m pip install google-auth requests
copy local.env.example local.env
notepad local.env
```
   Fill in the key path and your project id in `local.env`, then save. (`local.env` is read
   automatically, so you don't have to retype `set ...` in every terminal.)
4. Make one clip and listen to it:
```
py manage.py generate_audio --check "Баруун тийш эргээд 28 метр яв."
```
   If something is wrong, the command prints Google's message and a hint, such as "Turn on the
   Cloud Text-to-Speech API" or "Give the account the role Vertex AI User".
5. If it sounds good, make all the clips: `py manage.py generate_audio`, then `py manage.py runserver`.

Options in `local.env`: `GOOGLE_TTS_VOICE` (default `Kore`, female; others in Google's voice list, for
example `Charon` or `Puck`, male), `GOOGLE_TTS_MODEL` (default `gemini-2.5-flash-tts`; also
`gemini-2.5-pro-tts` or `gemini-3.1-flash-tts-preview`), and `GOOGLE_TTS_PROMPT` (a style instruction
such as how slowly to speak; it is not read aloud). Changing the voice, model or prompt makes new clips.

### Narakeet
```
set NARAKEET_API_KEY=your-key
set NARAKEET_VOICE=ankhmaa
set TTS_PROVIDER=narakeet
py manage.py generate_audio --check "Баруун тийш эргээд 28 метр яв."
```
Check the exact voice names on Narakeet's Mongolian voices page. `NARAKEET_SPEED` is 0.5 to 2.0.

### Your own voice
```
py manage.py recording_script      # writes recordings/script.csv and script.txt
```
Record each sentence (phone voice recorder is fine) and save the files in `recordings/` named by
number: `001.mp3`, `002.m4a`, ... (`.mp3 .m4a .wav .ogg` work). Then:
```
py manage.py import_recordings
set TTS_PROVIDER=recorded
py manage.py runserver
```
Numbers never change, so after adding rooms run `recording_script` again and record only the new lines.
A sentence with no recording is simply not played (the text still shows on screen).
Tip: the numbers in sentences ("28 метр") change per route, so expect a few dozen sentences per building.

If no clip can be played, the page shows a notice and the steps stay readable on screen.

## QR codes
Log in at /admin/, then open **/qr/** for a printable sheet with one QR code per checkpoint
(or click "QR хэвлэх" next to a point in the Nodes list). Each code contains a link such as
`http://<address>/?from=stairs-1`.

- Type the website address phones will use into the box at the top (e.g. `http://192.168.1.5:8000`)
  and press "Шинэчлэх". Codes made while the address is `127.0.0.1` only work on your own computer.
- For a real deployment set the `SITE_URL` environment variable so the address is filled in automatically.
- Only points that have a `qr_code` value get a card. Print with the "Хэвлэх" button; the
  grey staff notes at the bottom of each card are not printed.
- `facing` tells installers which way a person looks when scanning (0° = up on the floor plan).

## Testing on a phone
While `DEBUG` is on (the default) any address is accepted, so no settings need editing:
```
py manage.py runserver 0.0.0.0:8000
```
then open `http://<your computer's IP address>:8000/` on a phone on the same Wi-Fi.

## Going live (domain name)
- **Address.** The cleanest is a subdomain of the university's own domain (for example
  `zam.<university domain>`); ask the university's IT office. A separate `.mn` domain is bought
  from an accredited registrar. Phones need HTTPS (a padlock address), which most hosts provide free.
- **Settings** (environment variables): `DEBUG=0`, `SECRET_KEY=<long random text>`,
  `ALLOWED_HOSTS=zam.example.mn`, `SITE_URL=https://zam.example.mn`.
- **Before printing QR codes** set `SITE_URL`, open `/qr/` and check the address inside the codes.
  A code can't be edited after printing, so the address must stay the same for years.
- **Hosting.** Run with a production server (for example gunicorn behind nginx, or a host that
  supports Django), run `py manage.py collectstatic`, and back up `db.sqlite3` and `audio_cache/`.
- The admin panel (`/admin/`) must have strong passwords; only IT staff should have accounts.

## Where things are
- `navigation/models.py`   – the map: Building, Node, Edge, Place
- `navigation/services.py` – path-finding and the Mongolian sentences (see TEXT)
- `navigation/views.py`    – the API addresses, the website page and the QR sheet
- `navigation/frontend/index.html` – the visitor website
- `navigation/templates/navigation/qr_sheet.html` – printable QR page
- `navigation/management/commands/seed_demo.py` – sample data

## How the map works
Every spot a person can stand at is a **Node** with x/y coordinates in meters
(x = east, y = north). **Edges** join nodes. Turns are worked out from the angle between
two edges, so you never write left/right by hand. Put a QR code's text in a node's
`qr_code` field to make it a checkpoint, and set `facing` (0 = north, 90 = east) so the
first instruction knows which way the person is looking.
=======
# campus-voice-navigation
>>>>>>> 6a96ba731e9ae6531b47f86387974f242ec7b118
