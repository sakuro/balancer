#!/usr/bin/env python3
"""Rewrite the decoded balancer blueprint book (JSON -> JSON).

Usage: python3 -I scripts/rewrite_balancer_book.py INPUT.json OUTPUT_DIR

First, the top-level books named in REMOVED_BOOKS are dropped entirely.

Then, per leaf blueprint, in this order:
  1. Remove the bottom row if it consists only of north-facing belts.
  2. Remove the right column if it consists only of east-facing belts.
  3. Remove the top row if it consists only of north-facing belts.
  4. Block the unconnected output of unfiltered splitters (judged on the
     layout before steps 1-3).
  5. Replace every deconstruction-planner filter with a no-item filter.

Finally the result is written once per belt tier (VARIANTS): entities are
renamed to the tier, blueprints whose underground pairs span too far for the
tier are dropped, and the root book is relabelled.
"""

import copy
import json
import math
import os
import sys
from collections import Counter

BELTS = {"transport-belt", "fast-transport-belt", "express-transport-belt"}
SPLITTERS = {"splitter", "fast-splitter", "express-splitter"}
UNDERGROUNDS = {"underground-belt", "fast-underground-belt", "express-underground-belt"}
OTHER_1X1 = {"constant-combinator"}

# Factorio 2.0 directions are in 1/16 turns; an absent key means north.
NORTH, EAST, SOUTH, WEST = 0, 4, 8, 12
FORWARD = {NORTH: (0, -1), EAST: (1, 0), SOUTH: (0, 1), WEST: (-1, 0)}
# Counter-clockwise from the facing direction (y grows downwards).
LEFT = {NORTH: (-1, 0), EAST: (0, -1), SOUTH: (1, 0), WEST: (0, 1)}

# Belt tier variants: (file key, name prefix, underground gap at which a blueprint is dropped).
# The gap is the number of tiles between an underground pair; a tier whose
# maximum underground distance is N can span a gap of at most N - 1.
VARIANTS = [
    ("basic", "", 5),
    ("fast", "fast-", 7),
    ("express", "express-", 9),
    ("turbo", "turbo-", None),
]
TIER_PREFIXES = ("fast-", "express-", "turbo-")

REMOVED_BOOKS = {"other balancers", "downgrades", "FAQ"}

PLACEHOLDER = "deconstruction-planner"
NO_ITEM = "no-item"


def direction(entity):
    return entity.get("direction", NORTH)


def tile_of(x, y):
    return (math.floor(x), math.floor(y))


def footprint(entity):
    """Return the tiles an entity occupies; for splitters, ordered (left, right)."""
    name = entity["name"]
    x, y = entity["position"]["x"], entity["position"]["y"]
    if name in SPLITTERS:
        lx, ly = LEFT[direction(entity)]
        return [tile_of(x + 0.5 * lx, y + 0.5 * ly), tile_of(x - 0.5 * lx, y - 0.5 * ly)]
    if name in BELTS or name in UNDERGROUNDS or name in OTHER_1X1:
        return [tile_of(x, y)]
    raise ValueError(f"unknown entity: {name}")


def trim_edge(entities, axis, pick, facing=None):
    """Drop the outermost row (axis=1) / column (axis=0) if it is all belts.

    pick is max or min, selecting the far or near edge. If facing is given, the
    belts must also face that direction; otherwise any direction qualifies.
    """
    if not entities:
        return entities, False
    edge = pick(t[axis] for e in entities for t in footprint(e))
    on_edge = [e for e in entities if any(t[axis] == edge for t in footprint(e))]
    if all(e["name"] in BELTS and facing in (None, direction(e)) for e in on_edge):
        removed = {id(e) for e in on_edge}
        return [e for e in entities if id(e) not in removed], True
    return entities, False


def block_open_outputs(entities, occupied, stats):
    for e in entities:
        if e["name"] not in SPLITTERS or "filter" in e:
            continue
        d = direction(e)
        fx, fy = FORWARD[d]
        sides = ("left", "right")
        free = [
            side
            for side, (tx, ty) in zip(sides, footprint(e))
            if (tx + fx, ty + fy) not in occupied
        ]
        if len(free) == 1:
            e["filter"] = {"name": PLACEHOLDER, "quality": "normal", "comparator": "="}
            # The filtered item goes to the priority side, so point it at the free side.
            e["output_priority"] = free[0]
            stats["splitter_blocked"] += 1
        elif len(free) == 2:
            stats["splitter_both_free"] += 1


def replace_placeholder(entities, stats):
    for e in entities:
        if e.get("filter", {}).get("name") == PLACEHOLDER:
            e["filter"]["name"] = NO_ITEM
            stats["filter_replaced"] += 1


def rewrite_blueprint(bp, stats):
    entities = bp["entities"]
    # Judge splitter outputs on the original layout: trimmed edge belts are the
    # continuation of those outputs, not evidence that the output is open.
    occupied = {t for e in entities for t in footprint(e)}
    entities, bottom = trim_edge(entities, 1, max, NORTH)
    entities, right = trim_edge(entities, 0, max, EAST)
    entities, top = trim_edge(entities, 1, min, NORTH)
    stats["bottom_trimmed"] += bottom
    stats["right_trimmed"] += right
    stats["top_trimmed"] += top
    block_open_outputs(entities, occupied, stats)
    replace_placeholder(entities, stats)
    bp["entities"] = entities


def walk(node, stats):
    if "blueprint_book" in node:
        for child in node["blueprint_book"]["blueprints"]:
            walk(child, stats)
    else:
        stats["blueprints"] += 1
        rewrite_blueprint(node["blueprint"], stats)


def remove_books(book, stats):
    children = book["blueprint_book"]["blueprints"]
    kept = [c for c in children if c.get("blueprint_book", {}).get("label") not in REMOVED_BOOKS]
    removed = len(children) - len(kept)
    if removed != len(REMOVED_BOOKS):
        raise ValueError(f"expected {len(REMOVED_BOOKS)} books to remove, found {removed}")
    book["blueprint_book"]["blueprints"] = kept
    stats["books_removed"] += removed


def max_underground_gap(entities):
    """Largest tile gap between an underground entrance and its exit, or -1 if none."""
    undergrounds = {
        (e["position"]["x"], e["position"]["y"]): e
        for e in entities
        if e["name"] in UNDERGROUNDS
    }
    widest = -1
    for e in undergrounds.values():
        if e["type"] != "input":
            continue
        d = direction(e)
        fx, fy = FORWARD[d]
        x, y = e["position"]["x"], e["position"]["y"]
        # Only same-facing undergrounds can pair; perpendicular ones do not block.
        for step in range(1, 16):
            other = undergrounds.get((x + fx * step, y + fy * step))
            if other is not None and direction(other) == d:
                if other["type"] == "output":
                    widest = max(widest, step - 1)
                break
    return widest


def tier_name(name, prefix):
    for old in TIER_PREFIXES:
        if name.startswith(old):
            name = name[len(old):]
    return prefix + name


def retier(node, prefix, max_gap, stats):
    """Rename entities in place; return False if the blueprint must be dropped."""
    bp = node["blueprint"]
    if max_gap is not None and max_underground_gap(bp["entities"]) >= max_gap:
        stats["dropped_by_gap"] += 1
        return False
    for e in bp["entities"]:
        if e["name"] in BELTS | SPLITTERS | UNDERGROUNDS:
            e["name"] = tier_name(e["name"], prefix)
    return True


def retier_book(node, prefix, max_gap, stats):
    book = node["blueprint_book"]
    kept = []
    for child in book["blueprints"]:
        if "blueprint_book" in child:
            if retier_book(child, prefix, max_gap, stats):
                kept.append(child)
        elif retier(child, prefix, max_gap, stats):
            kept.append(child)
    if not kept:
        stats["empty_books_dropped"] += 1
        return False
    for i, child in enumerate(kept):
        child["index"] = i
    book["blueprints"] = kept
    if book.get("active_index", 0) >= len(kept):
        book["active_index"] = 0
    return True


def build_variant(book, prefix, max_gap, stats):
    result = copy.deepcopy(book)
    retier_book(result, prefix, max_gap, stats)
    root = result["blueprint_book"]
    root["label"] = f"[item={prefix}splitter] Balancer book"
    root["icons"] = [{"signal": {"name": f"{prefix}splitter"}, "index": 1}]
    return result


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    with open(argv[1], encoding="utf-8") as f:
        book = json.load(f)
    stats = Counter()
    remove_books(book, stats)
    walk(book, stats)
    for key, value in sorted(stats.items()):
        print(f"{key}: {value}", file=sys.stderr)
    os.makedirs(argv[2], exist_ok=True)
    for key, prefix, max_gap in VARIANTS:
        variant_stats = Counter()
        variant = build_variant(book, prefix, max_gap, variant_stats)
        path = os.path.join(argv[2], f"balancer_book.{key}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(variant, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"[{key}] {dict(sorted(variant_stats.items()))}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv)
