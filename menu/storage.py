from pathlib import Path
from uuid import uuid4

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage, default_storage
from django.core.files.utils import validate_file_name
from django.db.models import IntegerField
from django.db.models.functions import Length
from django.http import FileResponse, Http404
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

from .models import MediaFile


class DatabaseMediaStorage(Storage):
    """Store new images in the DB. Existing volume and bundled files stay readable."""

    def __init__(self):
        self.legacy = FileSystemStorage()

    def get_available_name(self, name, max_length=None):
        # Never reuse the path of an old missing photo still referenced by a dish.
        path = Path(name)
        unique = path.with_name(f"{uuid4().hex}{path.suffix}").as_posix()
        return super().get_available_name(unique, max_length=max_length)

    def _save(self, name, content):
        MediaFile.objects.create(name=name, content=b"".join(content.chunks()))
        return name

    def _open(self, name, mode="rb"):
        try:
            row = MediaFile.objects.get(pk=name)
        except MediaFile.DoesNotExist:
            return self.legacy.open(name, mode)
        return ContentFile(bytes(row.content), name=name)

    def exists(self, name):
        return MediaFile.objects.filter(pk=name).exists() or self.legacy.exists(name)

    def size(self, name):
        try:
            return MediaFile.objects.annotate(n=Length("content", output_field=IntegerField())).values_list("n", flat=True).get(pk=name)
        except MediaFile.DoesNotExist:
            return self.legacy.size(name)

    def delete(self, name):
        MediaFile.objects.filter(pk=name).delete()

    def url(self, name):
        return self.legacy.url(name)


def available_names(fields):
    """Check all gallery paths in one query without loading image bytes."""
    names = {field.name for field in fields if field}
    if isinstance(default_storage, DatabaseMediaStorage):
        found = set(MediaFile.objects.filter(pk__in=names).values_list("name", flat=True))
        return found | {name for name in names - found if default_storage.legacy.exists(name)}
    return {name for name in names if default_storage.exists(name)}


@require_safe
@cache_control(public=True, max_age=3600)
def serve_media(request, path):
    try:
        validate_file_name(path, allow_relative_path=True)
        if "\\" in path or Path(path).drive or len(path) > 255 or "\x00" in path:
            raise Http404
        stream = default_storage.open(path, "rb")
    except (SuspiciousFileOperation, FileNotFoundError, IsADirectoryError, NotADirectoryError, ValueError):
        raise Http404 from None
    return FileResponse(stream, filename=Path(path).name)
