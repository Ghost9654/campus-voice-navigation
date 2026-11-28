"""
Create a small sample building so you can try the system:
    python manage.py seed_demo
It matches the places in the website demo. Run it again to reset the sample data.
"""
from django.core.management.base import BaseCommand

from navigation.models import Building, Edge, Node, Place


class Command(BaseCommand):
    help = "Create the demo building (Main building) with sample rooms and routes."

    def handle(self, *args, **options):
        Building.objects.filter(name="Main building").delete()   # start fresh
        building = Building.objects.create(name="Main building")

        def node(key, name, kind, floor, x, y, facing=None, qr=None):
            return Node.objects.create(building=building, name=name, kind=kind,
                                       floor=floor, x=x, y=y, facing=facing, qr_code=qr)

        # --- Floor 1 ---
        entrance  = node("entrance", "Гол үүд", "checkpoint", 1, 0, 0, facing=0, qr="entrance")
        info_desk = node("info", "Лавлах ширээ", "checkpoint", 1, 0, 20, facing=0, qr="info-desk")
        east_turn = node("east", "Зүүн жигүүрийн эхлэл", "junction", 1, 25, 0)
        lab3      = node("lab3", "Лаб 3", "room", 1, 25, 15)
        library   = node("library", "Номын сан", "room", 1, -30, 20)
        stairs_1  = node("s1", "Гол шат", "stairs", 1, 0, 38, facing=0, qr="stairs-1")
        lift_1    = node("l1", "Лифт", "elevator", 1, 6, 38)

        # --- Basement (floor 0), floor 2 and floor 3 ---
        stairs_0 = node("s0", "Гол шат", "stairs", 0, 0, 38)
        lift_0   = node("l0", "Лифт", "elevator", 0, 6, 38)
        cafe     = node("cafe", "Хоолны газар", "room", 0, 0, 55)
        stairs_2 = node("s2", "Гол шат", "stairs", 2, 0, 38, facing=0, qr="stairs-2")
        lift_2   = node("l2", "Лифт", "elevator", 2, 6, 38)
        room204  = node("204", "204 тоот", "room", 2, 28, 38)
        stairs_3 = node("s3", "Гол шат", "stairs", 3, 0, 38, facing=0, qr="stairs-3")
        lift_3   = node("l3", "Лифт", "elevator", 3, 6, 38)
        dean_bend = node("dean_bend", "Коридорын булан", "junction", 3, -20, 38)
        dean     = node("dean", "Деканы өрөө", "room", 3, -20, 55)

        def link(a, b, kind="corridor"):
            Edge.objects.create(start=a, end=b, kind=kind)

        # Corridors on each floor
        link(entrance, info_desk); link(info_desk, stairs_1); link(stairs_1, lift_1)
        link(info_desk, library); link(entrance, east_turn); link(east_turn, lab3)
        link(stairs_0, lift_0); link(stairs_0, cafe)
        link(stairs_2, lift_2); link(lift_2, room204)
        link(stairs_3, lift_3); link(stairs_3, dean_bend); link(dean_bend, dean)
        # Stairs and lifts between floors
        for lower, upper in [(stairs_0, stairs_1), (stairs_1, stairs_2), (stairs_2, stairs_3)]:
            link(lower, upper, "stairs")
        for lower, upper in [(lift_0, lift_1), (lift_1, lift_2), (lift_2, lift_3)]:
            link(lower, upper, "elevator")

        # Places visitors can search for
        for name, detail, target, aliases in [
            ("Номын сан", "1-р давхар", library, "library,ном"),
            ("204 тоот", "2-р давхар", room204, "204"),
            ("Деканы өрөө", "3-р давхар", dean, "декан,dean"),
            ("Хоолны газар", "Зоорийн давхар", cafe, "цайны газар,cafeteria"),
            ("Компьютерийн лаб 3", "1-р давхар", lab3, "лаб,lab"),
        ]:
            Place.objects.create(name=name, detail=detail, node=target, aliases=aliases)

        if options["verbosity"] > 0:
            self.stdout.write(self.style.SUCCESS("Demo building created."))
