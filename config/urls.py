"""Top-level URL routes: the website, the admin panel and the visitor API."""
from django.contrib import admin
from django.urls import include, path

from navigation.views import home, qr_sheet

urlpatterns = [
    path("", home),
    path("qr/", qr_sheet, name="qr_sheet"),
    path("admin/", admin.site.urls),
    path("api/", include("navigation.urls")),
]
