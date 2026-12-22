from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from menu.storage import serve_media


urlpatterns = [
    path("favicon.ico", RedirectView.as_view(url="/static/images/favicon.svg", permanent=False)),
    path("admin/", admin.site.urls),
    path("reservation/", include("reservations.urls")),
    path("staff/", include("reservations.staff_urls")),
    re_path(r"^media/(?P<path>.+)$", serve_media),
    path("", include("menu.urls")),
]

handler404 = "menu.views.not_found"
