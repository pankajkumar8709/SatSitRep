import networkx as nx

from app.api.reach import Piece, band_road_ids, minutes_to_hospital, snap_points

# H(1) --5-- 2 --10-- 3 --20-- 4      and a flooded shortcut 1 --1-- 3, plus one-way 4 -> 5 (5 can reach nothing but 4's inbound)
PIECES = [
    Piece(10, 1, 2, 5.0, False, False),
    Piece(11, 2, 3, 10.0, False, False),
    Piece(12, 3, 4, 20.0, False, False),
    Piece(13, 1, 3, 1.0, False, True),      # flooded
    Piece(14, 4, 5, 3.0, True, False),      # one-way 4 -> 5 only
    Piece(15, 5, 6, 2.0, False, False),
    Piece(16, 8, 9, 1.0, False, False),     # island with no hospital
]


def test_pre_event_uses_flooded_shortcut():
    d = minutes_to_hospital(PIECES, [1], post=False)
    assert d[3] == 1.0 and d[2] == 5.0 and d[4] == 21.0


def test_post_event_drops_flooded_pieces():
    d = minutes_to_hospital(PIECES, [1], post=True)
    assert d[3] == 15.0 and d[4] == 35.0


def test_oneway_and_unreachable_nodes():
    d = minutes_to_hospital(PIECES, [1], post=False)
    assert 5 not in d and 6 not in d            # the one-way piece points away from the hospital
    assert 8 not in d and 9 not in d            # disconnected island


def test_matches_networkx_on_the_same_graph():
    g = nx.DiGraph()
    for p in PIECES:
        if p.flooded:
            continue
        g.add_edge(p.source, p.target, w=p.minutes)
        if not p.oneway:
            g.add_edge(p.target, p.source, w=p.minutes)
    want = nx.single_source_dijkstra_path_length(g.reverse(), 1, weight="w")
    assert minutes_to_hospital(PIECES, [1], post=True) == want


def test_band_ids_need_both_ends_inside_and_skip_flooded_after():
    d = minutes_to_hospital(PIECES, [1], post=True)
    assert sorted(band_road_ids(PIECES, d, True, 15)) == [10, 11]
    assert 13 not in band_road_ids(PIECES, d, True, 60)
    assert 13 in band_road_ids(PIECES, minutes_to_hospital(PIECES, [1], post=False), False, 15)


def test_snap_points_nearest_node_within_limit():
    nodes = {1: (88.0000, 27.0000), 2: (88.0100, 27.0000), 3: (89.0, 28.0)}
    got = snap_points(nodes, [(88.0001, 27.0001), (88.0099, 27.0000), (90.0, 29.0)])
    assert got == [1, 2]                      # the far point has no node within 500 m and is dropped
    assert snap_points({}, [(88.0, 27.0)]) == []
