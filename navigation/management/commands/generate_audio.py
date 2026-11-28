"""
Make the voice clips ahead of time, so visitors never wait for them:

    python manage.py generate_audio                 # every sentence of every route
    python manage.py generate_audio --check "Сайн байна уу"   # one test clip: listen to it first!

Run it again after you add rooms or change sentences; clips that exist are skipped.
"""
from django.core.management.base import BaseCommand, CommandError

from navigation.services import all_route_sentences
from navigation.speech import SpeechUnavailable, cache_file, get_audio


class Command(BaseCommand):
    help = "Create the spoken Mongolian clips for all routes."

    def add_arguments(self, parser):
        parser.add_argument("--check", metavar="TEXT", help="Make a single clip and print where it was saved.")

    def handle(self, *args, **options):
        if options["check"]:
            path = self.make(options["check"])
            self.stdout.write(self.style.SUCCESS(f"Saved: {path}\nOpen this file and listen to it."))
            return

        # 1. Every sentence the route finder can say.
        sentences = all_route_sentences()

        # 2. Make the clips that don't exist yet.
        missing = [text for text in sorted(sentences) if not cache_file(text).exists()]
        for number, text in enumerate(missing, start=1):
            self.make(text)
            self.stdout.write(f"[{number}/{len(missing)}] {text}")
        self.stdout.write(self.style.SUCCESS(
            f"{len(sentences)} sentences in total, {len(missing)} new clips made, {len(sentences) - len(missing)} already existed."))

    def make(self, text):
        try:
            return get_audio(text)
        except SpeechUnavailable as problem:
            raise CommandError(str(problem))
