"""
Write the list of sentences to record with your own voice:

    python manage.py recording_script

It creates recordings/script.csv (open it in Excel) and recordings/script.txt.
Each sentence gets a number that never changes. Run it again after adding rooms:
new sentences are added at the end, so recordings you already made stay valid.
"""
import csv

from django.conf import settings
from django.core.management.base import BaseCommand

from navigation.services import all_route_sentences


class Command(BaseCommand):
    help = "Create or update recordings/script.csv, the list of sentences to record."

    def handle(self, *args, **options):
        folder = settings.RECORDINGS_DIR
        folder.mkdir(parents=True, exist_ok=True)
        script_file = folder / "script.csv"

        # Keep the numbers that already exist, then add new sentences at the end.
        rows = []
        if script_file.exists():
            with open(script_file, encoding="utf-8-sig", newline="") as handle:
                rows = [(int(row["number"]), row["sentence"]) for row in csv.DictReader(handle)]
        known = {sentence for _, sentence in rows}
        next_number = max((number for number, _ in rows), default=0) + 1
        for sentence in sorted(all_route_sentences() - known):
            rows.append((next_number, sentence))
            next_number += 1

        with open(script_file, "w", encoding="utf-8-sig", newline="") as handle:   # utf-8-sig: Excel shows Cyrillic correctly
            writer = csv.writer(handle)
            writer.writerow(["number", "sentence"])
            writer.writerows((f"{number:03d}", sentence) for number, sentence in rows)
        with open(folder / "script.txt", "w", encoding="utf-8") as handle:
            handle.write("\n".join(f"{number:03d}   {sentence}" for number, sentence in rows) + "\n")

        self.stdout.write(self.style.SUCCESS(
            f"{len(rows)} sentences to record. Save each recording in {folder} as 001.mp3, 002.mp3 ... "
            f"(.m4a, .wav and .ogg also work), then run: python manage.py import_recordings"))
