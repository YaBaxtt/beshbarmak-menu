from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from PIL import Image

from .models import Category, Dish, DishImage, MediaFile
from .storage import DatabaseMediaStorage


@override_settings(STORAGES={
    **settings.STORAGES, "default": {"BACKEND": "menu.storage.DatabaseMediaStorage"},
})
class MediaTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(override_settings(MEDIA_ROOT=self.root))
        category = Category.objects.create(name_uz="Test", slug="media-test")
        self.dish = Dish.objects.create(category=category, name_uz="Test meal")
        data = BytesIO()
        Image.new("RGB", (4, 4), color="orange").save(data, format="PNG")
        self.photo = data.getvalue()

    def test_gallery_survives_new_web_filesystem(self):
        DishImage.objects.create(dish=self.dish, image="dishes/missing.png")
        item = DishImage.objects.create(dish=self.dish, image=ContentFile(self.photo, name="new.png"))
        self.assertEqual(item.image.size, len(self.photo))
        self.assertFalse((self.root / item.image.name).exists())
        with self.settings(MEDIA_ROOT=self.root / "new-container"):
            response = self.client.get("/")
            self.assertContains(response, item.image.url)
            self.assertNotContains(response, "missing.png")
            self.assertEqual(response.context["dish_data"][str(self.dish.pk)]["images"], [item.image.url])
            result = self.client.get(item.image.url)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result["Content-Type"], "image/png")
            self.assertEqual(b"".join(result.streaming_content), self.photo)
            self.assertEqual(DatabaseMediaStorage().open(item.image.name).read(), self.photo)

    def test_legacy_import_only_copies_referenced_files_and_preserves_bytes(self):
        item = DishImage.objects.create(dish=self.dish, image="dishes/old.png")
        source = self.root / item.image.name
        source.parent.mkdir()
        source.write_bytes(self.photo)
        (source.parent / "unrelated.png").write_bytes(self.photo)
        self.assertEqual(b"".join(self.client.get(item.image.url).streaming_content), self.photo)
        call_command("import_media", stdout=StringIO())
        self.assertFalse(MediaFile.objects.exists())
        call_command("import_media", "--apply", stdout=StringIO())
        source.write_bytes(b"changed")
        call_command("import_media", "--apply", stdout=StringIO())
        self.assertEqual(bytes(MediaFile.objects.get().content), self.photo)
        self.assertEqual(b"".join(self.client.get(item.image.url).streaming_content), self.photo)

    def test_unavailable_files_are_reported(self):
        DishImage.objects.create(dish=self.dish, image="dishes/missing.png")
        with self.assertRaises(CommandError):
            call_command("import_media", "--apply", stdout=StringIO(), stderr=StringIO())
        self.assertFalse(MediaFile.objects.exists())
        self.assertNotContains(self.client.get("/"), "missing.png")
