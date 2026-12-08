import networkx as nx
import numpy as np

from app.pipeline.network import (
    Way,
    bridge_index,
    build_graph,
    distances_to_hospital,
    reachability,
    snap,
    split_ways,
)


def w(osm, pts, cls="secondary", bridge=False, oneway=False):
    return Way(osm, [snap(x, y) for x, y in pts], cls, f"w{osm}", oneway, bridge)


# Village V1 -- bridge B -- junction J -- hospital H ; village V2 -- road -- J ; V3 only via V2
WAYS = [
    w(1, [(0.000, 0.0), (0.010, 0.0)], bridge=True),   # V1 to J (bridge)
    w(2, [(0.010, 0.0), (0.020, 0.0)]),                # J to H
    w(3, [(0.010, 0.0), (0.010, 0.010)]),              # J to V2
    w(4, [(0.010, 0.010), (0.010, 0.020)], bridge=True),  # V2 to V3 (bridge)
]


def setup():
    pieces = split_ways(WAYS)
    g = build_graph(pieces)
    node = lambda x, y: g.node_index[snap(x, y)]  # noqa: E731
    hosp = [node(0.020, 0.0)]
    sett = {1: node(0.0, 0.0), 2: node(0.010, 0.010), 3: node(0.010, 0.020)}
    return g, hosp, sett


def test_split_at_shared_vertex_only():
    pieces = split_ways(WAYS)
    assert len(pieces) == 4  # one piece per way, junction already at endpoints
    crossing = [w(10, [(0, 0), (1e-3, 0), (2e-3, 0)]), w(11, [(1e-3, -1e-3), (1e-3, 1e-3)])]
    assert len(split_ways(crossing)) == 2  # no shared vertex, so no split (overpass stays unconnected)
    shared = [w(10, [(0, 0), (1e-3, 0), (2e-3, 0)]), w(11, [(1e-3, 0), (1e-3, 1e-3)])]
    assert len(split_ways(shared)) == 3  # way 10 split at the shared vertex


def test_reachability_and_flooded_bridge():
    g, hosp, sett = setup()
    bridge1 = {i for i, p in enumerate(g.pieces) if p.osm_id == 1}
    r = reachability(g, sett | {9: None}, hosp, bridge1)
    assert r[1].status == "unreachable" and r[1].pre is not None and r[1].post is None
    assert r[2].status == "ok" and r[3].status == "ok"
    assert r[9].status == "no_road_data"
    assert r[1].route_pieces and r[1].hospital_node == hosp[0]


def test_delayed_status():
    pts = [w(1, [(0, 0), (0.01, 0)]), w(2, [(0.01, 0), (0.02, 0)]),
           w(3, [(0, 0), (0, 0.05), (0.02, 0.05), (0.02, 0)], cls="track")]
    g = build_graph(split_ways(pts))
    n = lambda x, y: g.node_index[snap(x, y)]  # noqa: E731
    flooded = {i for i, p in enumerate(g.pieces) if p.osm_id == 1}
    r = reachability(g, {1: n(0, 0)}, [n(0.02, 0)], flooded)
    assert r[1].status == "delayed" and r[1].post > 2 * r[1].pre


def test_bridge_index_ranking_and_restorable():
    g, hosp, sett = setup()
    buildings = {1: 10, 2: 5, 3: 7}
    flooded = {i for i, p in enumerate(g.pieces) if p.osm_id == 4}
    scores = bridge_index(g, sett, buildings, hosp, flooded)
    assert scores[0].osm_way_id == 1
    by = {s.osm_way_id: s for s in scores}
    assert by[1].people_isolated == 10 and by[1].settlements_isolated == 1
    assert by[4].people_isolated == 7 and by[4].status == "likely_impacted" and by[4].people_restorable == 7
    assert by[1].status == "operational" and by[1].people_restorable is None
    assert [s.rank for s in scores] == [1, 2]


def test_matches_networkx():
    g, hosp, sett = setup()
    G = nx.DiGraph()
    for s_, d_, w_ in zip(g.src, g.dst, g.w):
        G.add_edge(int(s_), int(d_), weight=float(w_))
    dist, _ = distances_to_hospital(g, hosp)
    for node in sett.values():
        assert abs(dist[node] - nx.shortest_path_length(G, node, hosp[0], weight="weight")) < 1e-9
    banned = {i for i, p in enumerate(g.pieces) if p.osm_id == 1}
    d2, _ = distances_to_hospital(g, hosp, banned_pieces=banned)
    G.remove_edges_from([(int(a), int(b)) for a, b, pc in zip(g.src, g.dst, g.piece) if pc in banned])
    assert not np.isfinite(d2[sett[1]])
    assert not nx.has_path(G, sett[1], hosp[0])