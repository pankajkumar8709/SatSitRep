"""Road graph, hospital reachability and Bridge Criticality Index (trd.md 5.6). Pure functions, no DB."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable

import numpy as np

from app.pipeline.config import CFG, PipelineConfig

Coord = tuple[int, int]  # coordinate snapped to 1e-6 degree
SNAP = 1_000_000


def snap(lon: float, lat: float) -> Coord:
    return (round(lon * SNAP), round(lat * SNAP))


def node_id(c: Coord) -> int:
    """Stable BIGINT id for a snapped coordinate."""
    return (c[0] + 180 * SNAP) * 1_000_000_000 + (c[1] + 90 * SNAP)


def haversine_m(a: Coord, b: Coord) -> float:
    lon1, lat1, lon2, lat2 = (a[0] / SNAP, a[1] / SNAP, b[0] / SNAP, b[1] / SNAP)
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(h))


@dataclass
class Way:
    osm_id: int
    coords: list[Coord]
    road_class: str
    name: str | None = None
    oneway: bool = False
    is_bridge: bool = False


@dataclass
class Piece:
    osm_id: int
    coords: list[Coord]
    road_class: str
    name: str | None
    oneway: bool
    is_bridge: bool
    length_m: float
    source: Coord
    target: Coord
    travel_min: float
    road_id: int = 0  # filled when stored


def split_ways(ways: Iterable[Way], cfg: PipelineConfig = CFG) -> list[Piece]:
    """Split each way at coordinates shared with another way (junctions) and at its endpoints.
    Overpasses with no shared vertex stay unconnected, as in OSM."""
    ways = list(ways)
    seen: dict[Coord, set[int]] = {}
    for w in ways:
        for c in set(w.coords):
            seen.setdefault(c, set()).add(w.osm_id)
    pieces: list[Piece] = []
    for w in ways:
        if len(w.coords) < 2:
            continue
        cur = [w.coords[0]]
        for c in w.coords[1:]:
            cur.append(c)
            is_end = c == w.coords[-1]
            if is_end or len(seen[c]) >= 2:
                if len(cur) >= 2:
                    length = sum(haversine_m(a, b) for a, b in zip(cur, cur[1:]))
                    speed = cfg.speeds_kph.get(w.road_class)
                    if speed and length > 0:
                        pieces.append(Piece(w.osm_id, cur, w.road_class, w.name, w.oneway, w.is_bridge, length,
                                            cur[0], cur[-1], length / 1000.0 / speed * 60.0))
                cur = [c]
    return pieces


@dataclass
class Graph:
    node_index: dict[Coord, int]
    src: np.ndarray
    dst: np.ndarray
    w: np.ndarray
    piece: np.ndarray  # index into pieces for every directed edge
    pieces: list[Piece]

    @property
    def n(self) -> int:
        return len(self.node_index)


def build_graph(pieces: list[Piece]) -> Graph:
    idx: dict[Coord, int] = {}
    for p in pieces:
        for c in (p.source, p.target):
            idx.setdefault(c, len(idx))
    s, d, w, pc = [], [], [], []
    for i, p in enumerate(pieces):
        a, b = idx[p.source], idx[p.target]
        s.append(a); d.append(b); w.append(p.travel_min); pc.append(i)
        if not p.oneway:
            s.append(b); d.append(a); w.append(p.travel_min); pc.append(i)
    return Graph(idx, np.array(s, int), np.array(d, int), np.array(w, float), np.array(pc, int), pieces)


def distances_to_hospital(g: Graph, hospital_nodes: list[int], banned_pieces: set[int] | None = None,
                          extra_allowed: set[int] | None = None, want_paths_for: list[int] | None = None) -> tuple[np.ndarray, dict[int, tuple[int, list[int]]]]:
    """Time (minutes) from every node to the nearest hospital. np.inf if unreachable.
    banned_pieces are removed. Uses a reversed graph with a virtual super-source joined to every hospital at cost 0.
    If want_paths_for is given, also returns {node: (hospital_node, [piece indices])} along the shortest path."""
    import igraph as ig

    banned = banned_pieces or set()
    keep = np.array([pc not in banned for pc in g.piece], bool) if banned else np.ones(len(g.piece), bool)
    if extra_allowed:
        keep |= np.isin(g.piece, list(extra_allowed))
    n = g.n
    sup = n
    # reverse every edge: original a->b becomes b->a
    edges = list(zip(g.dst[keep].tolist(), g.src[keep].tolist()))
    weights = g.w[keep].tolist()
    pieces = g.piece[keep].tolist()
    for h in hospital_nodes:
        edges.append((sup, h)); weights.append(0.0); pieces.append(-1)
    graph = ig.Graph(n=n + 1, edges=edges, directed=True)
    dist = np.array(graph.distances(source=sup, weights=weights, mode="out")[0], float)[:n]
    paths: dict[int, tuple[int, list[int]]] = {}
    if want_paths_for:
        for node in want_paths_for:
            if not np.isfinite(dist[node]):
                continue
            ep = graph.get_shortest_paths(sup, to=node, weights=weights, mode="out", output="epath")[0]
            # path runs super -> hospital -> ... -> node in reversed graph = node -> ... -> hospital in original
            if not ep:
                continue
            first = graph.es[ep[0]]
            hosp = first.target
            used = [pieces[e] for e in reversed(ep[1:])]
            paths[node] = (hosp, [u for u in used if u >= 0])
    return dist, paths


@dataclass
class Reach:
    pre: float | None
    post: float | None
    status: str
    hospital_node: int | None = None
    route_pieces: list[int] = field(default_factory=list)


def reachability(g: Graph, settlement_nodes: dict[int, int | None], hospital_nodes: list[int], flooded_pieces: set[int],
                 cfg: PipelineConfig = CFG) -> dict[int, Reach]:
    """settlement_nodes: settlement id -> graph node (None when it has no road data)."""
    snapped = [n for n in settlement_nodes.values() if n is not None]
    pre, paths = distances_to_hospital(g, hospital_nodes, want_paths_for=snapped)
    post, _ = distances_to_hospital(g, hospital_nodes, banned_pieces=flooded_pieces)
    out: dict[int, Reach] = {}
    for sid, node in settlement_nodes.items():
        if node is None:
            out[sid] = Reach(None, None, "no_road_data")
            continue
        a, b = pre[node], post[node]
        if not np.isfinite(a):
            out[sid] = Reach(None, None, "no_pre_access")
            continue
        hosp, route = paths.get(node, (None, []))
        if not np.isfinite(b):
            st = "unreachable"
        elif b > cfg.delayed_factor * a and b - a > 1e-9:
            st = "delayed"
        else:
            st = "ok"
        out[sid] = Reach(float(a), None if not np.isfinite(b) else float(b), st, hosp, route)
    return out


@dataclass
class BridgeScore:
    osm_way_id: int
    piece_ids: list[int]
    people_isolated: int
    settlements_isolated: int
    people_restorable: int | None
    status: str
    rank: int = 0


def bridge_index(g: Graph, settlement_nodes: dict[int, int | None], buildings: dict[int, int], hospital_nodes: list[int],
                 flooded_pieces: set[int]) -> list[BridgeScore]:
    """Remove each bridge (all pieces of one OSM way) alone from the pre graph. Rank by people isolated."""
    by_way: dict[int, list[int]] = {}
    for i, p in enumerate(g.pieces):
        if p.is_bridge:
            by_way.setdefault(p.osm_id, []).append(i)
    snapped = {sid: n for sid, n in settlement_nodes.items() if n is not None}
    base_pre, _ = distances_to_hospital(g, hospital_nodes)
    base_post, _ = distances_to_hospital(g, hospital_nodes, banned_pieces=flooded_pieces)
    out: list[BridgeScore] = []
    for way, pids in by_way.items():
        d, _ = distances_to_hospital(g, hospital_nodes, banned_pieces=set(pids))
        lost = [sid for sid, n in snapped.items() if np.isfinite(base_pre[n]) and not np.isfinite(d[n])]
        impacted = any(pid in flooded_pieces for pid in pids)
        restorable: int | None = None
        if impacted:
            d2, _ = distances_to_hospital(g, hospital_nodes, banned_pieces=flooded_pieces - set(pids))
            back = [sid for sid, n in snapped.items() if not np.isfinite(base_post[n]) and np.isfinite(d2[n]) and np.isfinite(base_pre[n])]
            restorable = int(sum(buildings.get(s, 0) for s in back))
        out.append(BridgeScore(way, pids, int(sum(buildings.get(s, 0) for s in lost)), len(lost), restorable,
                               "likely_impacted" if impacted else "operational"))
    out.sort(key=lambda b: (-b.people_isolated, -b.settlements_isolated, b.osm_way_id))
    for i, b in enumerate(out, start=1):
        b.rank = i
    return out


def nearest_nodes(g: Graph, points: list[tuple[float, float]], max_m: float) -> list[int | None]:
    """Snap lon/lat points to the nearest graph node within max_m."""
    from scipy.spatial import cKDTree

    if not g.node_index:
        return [None] * len(points)
    coords = list(g.node_index.keys())
    lat0 = np.mean([c[1] for c in coords]) / SNAP
    kx = 111_320.0 * math.cos(math.radians(lat0))
    ky = 110_574.0
    xy = np.array([[c[0] / SNAP * kx, c[1] / SNAP * ky] for c in coords])
    tree = cKDTree(xy)
    q = np.array([[lon * kx, lat * ky] for lon, lat in points]) if points else np.zeros((0, 2))
    if not len(q):
        return []
    dist, ix = tree.query(q)
    return [int(i) if d <= max_m else None for d, i in zip(dist, ix)]


def count_within(points: list[tuple[float, float]], centers: list[tuple[float, float]], radius_m: float) -> list[int]:
    """Number of points within radius of each center (used for the building-count proxy)."""
    from scipy.spatial import cKDTree

    if not centers:
        return []
    if not points:
        return [0] * len(centers)
    lat0 = float(np.mean([p[1] for p in points]))
    kx, ky = 111_320.0 * math.cos(math.radians(lat0)), 110_574.0
    tree = cKDTree(np.array([[x * kx, y * ky] for x, y in points]))
    res = tree.query_ball_point(np.array([[x * kx, y * ky] for x, y in centers]), r=radius_m)
    return [len(r) for r in res]


__all__ = ["Way", "Piece", "Graph", "Reach", "BridgeScore", "snap", "split_ways", "build_graph", "reachability",
           "bridge_index", "node_id", "nearest_nodes", "count_within", "distances_to_hospital", "haversine_m"]
_ = Any
