from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.management.base import BaseCommand, CommandError
from PIL import Image

from menu.models import DishImage, MediaFile, Promotion, RestaurantSettings
from reservations.models import DiningSpace


class Command(BaseCommand):
    help = "Check or import referenced photos from a media backup, preserving existing uploads."

    def add_arguments(self, parser):
        parser.add_argument("--source", default=settings.MEDIA_ROOT)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        source = FileSystemStorage(location=options["source"])
        names = set()
        for model, field in (
            (DishImage, "image"), (Promotion, "image"), (RestaurantSettings, "logo"),
            (RestaurantSettings, "hero_image"), (DiningSpace, "image"),
        ):
            names.update(model.objects.exclude(**{field: ""}).values_list(field, flat=True))
        stored = set(MediaFile.objects.filter(pk__in=names).values_list("pk", flat=True))
        missing = 0
        for name in sorted(names - stored):
            try:
                with source.open(name, "rb") as file:
                    Image.open(file).verify()
                    if options["apply"]:
                        file.seek(0)
                        MediaFile.objects.get_or_create(name=name, defaults={"content": file.read()})
            except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
                missing += 1
                self.stderr.write(f"Missing or invalid: {name}")
        self.stdout.write(
            f"Referenced: {len(names)}, already in database: {len(stored)}, "
            f"valid files: {len(names) - len(stored) - missing}, missing: {missing}"
        )
        if missing:
            raise CommandError("Some original images are unavailable.")
