"""Django's built-in admin panel gives staff forms for editing the map."""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import Building, Edge, Node, Place


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("name",)


@admin.register(Node)
class NodeAdmin(admin.ModelAdmin):
    list_display = ("name", "building", "floor", "kind", "x", "y", "qr_code", "print_qr")
    list_filter = ("building", "floor", "kind")
    search_fields = ("name", "qr_code")

    @admin.display(description="QR")
    def print_qr(self, node):
        """A link that opens the printable QR code for this checkpoint."""
        if not node.qr_code:
            return "-"
        return format_html('<a href="{}?code={}" target="_blank">QR хэвлэх</a>', reverse("qr_sheet"), node.qr_code)


@admin.register(Edge)
class EdgeAdmin(admin.ModelAdmin):
    list_display = ("start", "end", "kind", "accessible", "is_open")
    list_filter = ("kind", "accessible", "is_open")


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "detail", "node")
    search_fields = ("name", "aliases")


# Titles shown at the top of the admin panel
admin.site.site_header = "ЗамХоолой – удирдлага"
admin.site.site_title = "ЗамХоолой"
admin.site.index_title = "Газрын зураг засах · QR кодыг /qr/ хаягаас хэвлэнэ"
