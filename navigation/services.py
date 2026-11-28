"""
The brain of the system. Two jobs:

  1. find_route()     - shortest path between two nodes (Dijkstra, via networkx)
  2. describe_route() - turn that path into spoken steps such as
                        "Зүүн тийш эргээд 30 метр яв."

Edit the TEXT dictionary below to change any sentence the voice says.
"""
import math

import networkx as nx

from .models import Edge, Node, Place

# ---------- Sentences (Mongolian). {placeholders} are filled in by the code. ----------
TEXT = {
    "walk":        "{distance} метр яв.",
    "left":        "Зүүн тийш эргээд {distance} метр яв.",
    "right":       "Баруун тийш эргээд {distance} метр яв.",
    "back":        "Эргэж буцаад {distance} метр яв.",
    "stairs_up":   "Шатаар {floor} гар.",
    "stairs_down": "Шатаар {floor} буу.",
    "lift_up":     "Лифтээр {floor} гар.",
    "lift_down":   "Лифтээр {floor} буу.",
    "arrive":      "Та хүрлээ. {place} энд байна.",
}

TURN_THRESHOLD = 30   # degrees; smaller bends count as "straight ahead"
BACK_THRESHOLD = 150  # degrees; bigger turns mean "turn around"


class NoRouteError(Exception):
    """Raised when two places are not connected (e.g. a corridor is closed)."""


def floor_label(floor):
    """Mongolian wording for a floor, in the 'to the ...' (dative) form."""
    return "зоорийн давхарт" if floor == 0 else f"{floor}-р давхарт"


# ---------- 1. Path-finding ----------
def build_graph(building_id, accessible_only=False):
    """Load nodes and open edges from the database into a networkx graph."""
    graph = nx.Graph()   # undirected: every link can be walked both ways
    edges = Edge.objects.filter(start__building_id=building_id, is_open=True).select_related("start", "end")
    if accessible_only:
        edges = edges.filter(accessible=True)
    for edge in edges:
        graph.add_edge(edge.start_id, edge.end_id, weight=edge.length, edge=edge)
    return graph


def find_route(start, end, accessible_only=False):
    """Return the list of Node objects from start to end, shortest first."""
    if start.building_id != end.building_id:
        raise NoRouteError("Different buildings are not connected yet.")
    if start.id == end.id:
        return [start]
    graph = build_graph(start.building_id, accessible_only)
    try:
        ids = nx.shortest_path(graph, start.id, end.id, weight="weight")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        raise NoRouteError("No route found between these places.")
    nodes = Node.objects.in_bulk(ids)
    return [nodes[i] for i in ids]


# ---------- 2. Turning a path into spoken steps ----------
def compass_heading(dx, dy):
    """Direction of a movement: 0 = north, 90 = east, 180 = south, 270 = west."""
    return math.degrees(math.atan2(dx, dy)) % 360


def signed_turn(old_heading, new_heading):
    """Turn needed to go from one heading to another. Positive = right, negative = left."""
    return (new_heading - old_heading + 540) % 360 - 180


def describe_route(path, place_name):
    """
    Convert a list of Nodes into a list of steps:
      {"direction": "left", "text": "...", "distance": 30}
    The 'direction' value matches the icon names used by the website.

    Assumption: after stairs or a lift, the person keeps facing the same way.
    """
    steps = []
    heading = path[0].facing      # None if we don't know which way the person faces
    leg = None                    # the stretch of walking we are currently adding up

    def close_leg():
        """Finish the current stretch of walking and add it as a step."""
        nonlocal leg
        if leg and leg["distance"] >= 1:
            distance = round(leg["distance"])
            direction = leg["turn"] or "straight"
            template = TEXT[leg["turn"]] if leg["turn"] else TEXT["walk"]
            steps.append({"direction": direction, "text": template.format(distance=distance), "distance": distance})
        leg = None

    for a, b in zip(path, path[1:]):
        # --- Moving between floors: stairs or lift ---
        if a.floor != b.floor:
            close_leg()
            kind = "stairs" if a.kind == "stairs" else "lift"
            way = "up" if b.floor > a.floor else "down"
            last = steps[-1] if steps else None
            if last and last.get("vertical") == (kind, way):    # e.g. lift from floor 1 to 3: one step
                last["to_floor"] = b.floor
            else:
                steps.append({"direction": way, "vertical": (kind, way), "to_floor": b.floor, "distance": 0})
            last = steps[-1]
            last["text"] = TEXT[f"{kind}_{way}"].format(floor=floor_label(last["to_floor"]))
            continue

        # --- Walking along a corridor ---
        dx, dy = b.x - a.x, b.y - a.y
        if math.hypot(dx, dy) < 0.01:
            continue                                  # two nodes at the same spot: nothing to walk
        new_heading = compass_heading(dx, dy)
        turn_word = None
        if heading is not None:
            turn = signed_turn(heading, new_heading)
            if abs(turn) >= BACK_THRESHOLD:
                turn_word = "back"
            elif abs(turn) >= TURN_THRESHOLD:
                turn_word = "right" if turn > 0 else "left"
        if leg is None or turn_word:                  # a turn starts a new stretch
            close_leg()
            leg = {"turn": turn_word, "distance": 0.0}
        leg["distance"] += math.hypot(dx, dy)
        heading = new_heading

    close_leg()
    steps.append({"direction": "arrive", "text": TEXT["arrive"].format(place=place_name), "distance": 0})

    for step in steps:                                # remove internal bookkeeping keys
        step.pop("vertical", None)
        step.pop("to_floor", None)
    return steps


def all_route_sentences():
    """Every sentence the route finder can say, starting from each QR checkpoint.
    Used to make voice clips (or a recording script) ahead of time."""
    sentences = set()
    for start in Node.objects.filter(qr_code__isnull=False):
        for place in Place.objects.select_related("node"):
            for accessible in (False, True):
                try:
                    path = find_route(start, place.node, accessible_only=accessible)
                except NoRouteError:
                    continue
                sentences.update(step["text"] for step in describe_route(path, place.name))
    return sentences
