"""
The map of the university, stored as a graph.

  Building  ->  has many Nodes (points a person can stand at)
  Node      ->  joined to other Nodes by Edges (corridors, stairs, lifts)
  Place     ->  a name people can search for (e.g. "Library"), pointing at a Node

Coordinates are in METERS on the floor plan:
  x grows to the east (right on the plan), y grows to the north (up on the plan).
"""
import math

from django.core.exceptions import ValidationError
from django.db import models

# How far (in "meters") we count a staircase or lift ride when comparing routes.
VERTICAL_COST = 12


class Building(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Node(models.Model):
    KINDS = [
        ("checkpoint", "QR checkpoint"),
        ("junction", "Junction"),
        ("room", "Room door"),
        ("stairs", "Stairs"),
        ("elevator", "Elevator"),
    ]

    building = models.ForeignKey(Building, on_delete=models.CASCADE, related_name="nodes")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=KINDS, default="junction")
    floor = models.SmallIntegerField(default=1, help_text="0 = basement, 1 = first floor, ...")
    x = models.FloatField(help_text="Meters east on the floor plan")
    y = models.FloatField(help_text="Meters north on the floor plan")
    facing = models.FloatField(
        null=True, blank=True,
        help_text="Direction a person faces when scanning here. 0 = north, 90 = east, 180 = south, 270 = west.",
    )
    qr_code = models.SlugField(
        unique=True, null=True, blank=True,
        help_text="Text stored in the QR code printed for this spot",
    )

    def save(self, *args, **kwargs):
        # An empty form field would save "" and clash with other empty codes.
        if not self.qr_code:
            self.qr_code = None
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} (floor {self.floor})"


class Edge(models.Model):
    """A walkable link between two nodes. Links work in both directions."""
    KINDS = [("corridor", "Corridor"), ("stairs", "Stairs"), ("elevator", "Elevator")]

    start = models.ForeignKey(Node, on_delete=models.CASCADE, related_name="edges_out")
    end = models.ForeignKey(Node, on_delete=models.CASCADE, related_name="edges_in")
    kind = models.CharField(max_length=20, choices=KINDS, default="corridor")
    accessible = models.BooleanField(default=True, help_text="Usable with a wheelchair or stroller")
    is_open = models.BooleanField(default=True, help_text="Untick to close this link, e.g. for repairs")

    @property
    def length(self):
        """Walking distance in meters."""
        if self.start.floor != self.end.floor:
            return VERTICAL_COST
        return math.hypot(self.end.x - self.start.x, self.end.y - self.start.y)

    def clean(self):
        if self.start.building_id != self.end.building_id:
            raise ValidationError("Both ends must be in the same building.")
        changes_floor = self.start.floor != self.end.floor
        if changes_floor and self.kind == "corridor":
            raise ValidationError("A link between floors must be stairs or an elevator.")
        if not changes_floor and self.kind != "corridor":
            raise ValidationError("Stairs and elevators must join two different floors.")

    def save(self, *args, **kwargs):
        if self.kind == "stairs":
            self.accessible = False
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.start.name} - {self.end.name}"


class Place(models.Model):
    """Something a visitor can search for and walk to."""
    name = models.CharField(max_length=100)
    detail = models.CharField(max_length=100, blank=True, help_text="Shown under the name, e.g. the floor")
    aliases = models.CharField(max_length=200, blank=True, help_text="Other words people may type, separated by commas")
    node = models.ForeignKey(Node, on_delete=models.CASCADE, related_name="places")

    def __str__(self):
        return self.name
