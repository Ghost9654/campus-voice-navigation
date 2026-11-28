"""
The visitor API. The website calls these two addresses:

  GET /api/places/?q=lib
  GET /api/checkpoint/?code=entrance      name of the spot a QR code belongs to
  GET /api/speech/?text=...&sig=...       mp3 of a sentence (links are given out by /api/route/)
  GET /api/route/?from=entrance&to=3&accessible=1
        from        QR code text of where the person is standing
        from_place  (instead of "from") id of a place, e.g. the room they're next to
        to          id of the destination place
        accessible  1 = avoid stairs
"""
from pathlib import Path
from urllib.parse import quote, urlparse

import segno
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import render

from .models import Node, Place
from .services import NoRouteError, describe_route, find_route
from .speech import AUDIO_TYPES, SpeechUnavailable, audio_url, get_audio, is_valid_signature

# The website itself is one HTML file that Django serves at the home address.
FRONTEND_FILE = Path(__file__).resolve().parent / "frontend" / "index.html"


def home(request):
    """The visitor website. Open /?from=<qr code> to set the starting point."""
    return HttpResponse(FRONTEND_FILE.read_text(encoding="utf-8"))


def checkpoint(request):
    """Tell the website which spot a QR code belongs to."""
    node = Node.objects.filter(qr_code=request.GET.get("code", "")).first()
    if node is None:
        return JsonResponse({"error": "Unknown QR code."}, status=404)
    return JsonResponse({"name": node.name, "floor": node.floor})


def places(request):
    """List places, optionally filtered by a search word."""
    query = request.GET.get("q", "").strip()
    found = Place.objects.select_related("node")
    if query:
        found = found.filter(Q(name__icontains=query) | Q(aliases__icontains=query))
    data = [{"id": p.id, "name": p.name, "detail": p.detail, "floor": p.node.floor} for p in found]
    return JsonResponse({"places": data})


def route(request):
    """Work out the spoken steps from where the person is to where they want to go."""
    # 1. Where is the person?
    qr_code = request.GET.get("from")
    from_place = request.GET.get("from_place")
    if qr_code:
        start = Node.objects.filter(qr_code=qr_code).first()
    elif from_place and from_place.isdigit():
        place = Place.objects.select_related("node").filter(id=from_place).first()
        start = place.node if place else None
    else:
        return JsonResponse({"error": "Give 'from' (QR code) or 'from_place' (place id)."}, status=400)
    if start is None:
        return JsonResponse({"error": "Starting point not found."}, status=404)

    # 2. Where do they want to go?
    destination_id = request.GET.get("to", "")
    destination = Place.objects.select_related("node").filter(id=destination_id).first() if destination_id.isdigit() else None
    if destination is None:
        return JsonResponse({"error": "Destination not found."}, status=404)

    # 3. Find and describe the route
    try:
        path = find_route(start, destination.node, accessible_only=request.GET.get("accessible") == "1")
    except NoRouteError as problem:
        return JsonResponse({"error": str(problem)}, status=404)

    steps = describe_route(path, destination.name)
    for step in steps:
        link = audio_url(step["text"])      # where the website can fetch the spoken version
        if link:
            step["audio"] = link
    return JsonResponse({
        "from": start.name,
        "to": destination.name,
        "total_distance": sum(s["distance"] for s in steps),
        "steps": steps,
    })


def speech(request):
    """Play a sentence as Mongolian speech. Needs the signature that /api/route/ hands out."""
    text = request.GET.get("text", "")
    if not text or len(text) > 300 or not is_valid_signature(text, request.GET.get("sig", "")):
        return HttpResponse("Bad link.", status=403)
    try:
        path = get_audio(text)
    except SpeechUnavailable as problem:
        return JsonResponse({"error": str(problem)}, status=503)
    response = FileResponse(open(path, "rb"), content_type=AUDIO_TYPES.get(path.suffix, "audio/mpeg"))
    response["Cache-Control"] = "public, max-age=31536000"   # a clip never changes, so browsers may keep it
    return response


# ---------- Printable QR codes (staff only) ----------
COMPASS = ["хойд", "зүүн хойд", "зүүн", "зүүн өмнөд", "өмнөд", "баруун өмнөд", "баруун", "баруун хойд"]


@staff_member_required
def qr_sheet(request):
    """
    A page of printable QR codes, one per checkpoint.
      /qr/                      all checkpoints
      /qr/?code=stairs-1        just one
      /qr/?base=http://192.168.1.5:8000   change the website address inside the codes
    """
    # The address written inside the codes must be reachable from visitors' phones.
    base = (request.GET.get("base") or settings.SITE_URL or request.build_absolute_uri("/")).strip()
    if not base.startswith(("http://", "https://")):
        base = "http://" + base
    base = base.rstrip("/")
    only_this_computer = urlparse(base).hostname in ("localhost", "127.0.0.1", "::1")

    nodes = Node.objects.filter(qr_code__isnull=False).select_related("building")
    if request.GET.get("code"):
        nodes = nodes.filter(qr_code=request.GET["code"])
    nodes = nodes.order_by("building__name", "floor", "name")

    cards = []
    for node in nodes:
        link = f"{base}/?from={quote(node.qr_code)}"
        # Error correction "q" keeps the code readable even when the sticker gets scuffed.
        svg = segno.make(link, error="q").svg_inline(scale=6, dark="#0a2f1c", light="#ffffff")
        floor_text = "Зоорийн давхар" if node.floor == 0 else f"{node.floor}-р давхар"
        facing_text = None
        if node.facing is not None:
            facing_text = f"{round(node.facing)}° ({COMPASS[round(node.facing / 45) % 8]})"
        cards.append({"node": node, "link": link, "svg": svg, "floor_text": floor_text, "facing_text": facing_text})

    return render(request, "navigation/qr_sheet.html",
                  {"cards": cards, "base": base, "only_this_computer": only_this_computer})
