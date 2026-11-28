"""
Use your own recordings as the voice:

    python manage.py import_recordings

Looks in recordings/ for files named like the numbers in script.csv (001.mp3, 002.m4a ...)
and copies them where the website looks for them. Then set TTS_PROVIDER=recorded.
"""
import csv
import shutil

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from navigation.speech import AUDIO_TYPES, cache_file, cache_key


class Command(BaseCommand):
    help = "Import the recordings listed in recordings/script.csv."

    def handle(self, *args, **options):
        folder = settings.RECORDINGS_DIR
        script_file = folder / "script.csv"
        if not script_file.exists():
            raise CommandError("No script yet. Run:  python manage.py recording_script")

        with open(script_file, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))

        imported, missing = 0, []
        target_folder = settings.AUDIO_CACHE_DIR
        target_folder.mkdir(parents=True, exist_ok=True)
        for row in rows:
            number, sentence = row["number"], row["sentence"]
            source = next((folder / f"{number}{ext}" for ext in AUDIO_TYPES if (folder / f"{number}{ext}").exists()), None)
            if source is None:
                missing.append(number)
                continue
            old = cache_file(sentence, voice="recorded")            # replace an older recording of this sentence
            if old.exists():
                old.unlink()
            shutil.copyfile(source, target_folder / f"{cache_key(sentence, 'recorded')}{source.suffix}")
            imported += 1

        self.stdout.write(self.style.SUCCESS(f"{imported} recordings imported."))
        if missing:
            self.stdout.write(f"Still missing: {', '.join(missing)}")
