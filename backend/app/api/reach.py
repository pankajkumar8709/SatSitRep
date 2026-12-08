"""Travel-time reach to the nearest hospital (isochrone bands), computed from the stored road pieces.

Pure Python (heapq), so the deployed API needs no graph or raster library. Pre-event uses every road piece; post-event drops
the pieces flagged as flooded, exactly like the pipeline reachability step (trd.md 5.6)."""
from __future__ import annotations

import heapq
import math
from collections.abc import Iterable
from typing import NamedTuple

BANDS_MIN = (15, 30, 60, 120, 240)   # mountain valleys are often hours from a hospital
BUFFER_M = 300
SNAP_M = 500.0       # same as the pipeline: a hospital further than this from a road node is not routable


class Piece(NamedTuple):
    road_id: int
    source: int
    target: int
    minutes: float
    oneway: bool
    flooded: bool


def minutes_to_hospital(pieces: Iterable[Piece], hospital_nodes: Iterable[int], post: bool) -> dict[int, float]:
    """Shortest travel time from every node to the nearest hospital node (minutes). Unreachable nodes are absent.

    Runs Dijkstra on the reversed graph from all hospital nodes at once."""
    rev: dict[int, list[tuple[int, float]]] = {}
    for p in pieces:
        if post and p.flooded:
            continue
        rev.setdefault(p.target, []).append((p.source, p.minutes))        # travelling source -> target
        if not p.oneway:
            rev.setdefault(p.source, []).append((p.target, p.minutes))    # and target -> source
    dist: dict[int, float] = {}
    heap: list[tuple[float, int]] = [(0.0, n) for n in set(hospital_nodes)]
    heapq.heapify(heap)
    while heap:
        d, n = heapq.heappop(heap)
        if n in dist:
            continue
        dist[n] = d
        for m, w in rev.get(n, ()):
            if m not in dist:
                heapq.heappush(heap, (d + w, m))
    return dist


def band_road_ids(pieces: Iterable[Piece], dist: dict[int, float], post: bool, limit_min: float) -> list[int]:
    """Road pieces fully inside the band: both ends reachable within limit_min (flooded pieces excluded for post-event)."""
    out: list[int] = []
    for p in pieces:
        if post and p.flooded:
            continue
        a, b = dist.get(p.source), dist.get(p.target)
        if a is not None and b is not None and max(a, b) <= limit_min:
            out.append(p.road_id)
    return out


def snap_points(nodes: dict[int, tuple[float, float]], points: Iterable[tuple[float, float]], max_m: float = SNAP_M) -> list[int]:
    """Nearest road node (lon, lat) for each point within max_m metres. Points with no node that close are dropped."""
    if not nodes:
        return []
    ids = list(nodes)
    out: list[int] = []
    for lon, lat in points:
        kx = 111_320.0 * math.cos(math.radians(lat))
        best_id, best = -1, max_m
        for n in ids:
            x, y = nodes[n]
            d = math.hypot((x - lon) * kx, (y - lat) * 110_574.0)
            if d <= best:
                best_id, best = n, d
        if best_id != -1:
            out.append(best_id)
    return out
