"""Overpass -> GeoJSON conversion (no network)."""
from datetime import date

from app.pipeline.osm import build_query, is_human_health_facility, to_features


def test_query_has_snapshot_date_and_bbox_order():
    q = build_query("roads", (88.4, 27.18, 88.7, 27.5), date(2023, 10, 3))
    assert '[date:"2023-10-03T00:00:00Z"]' in q
    assert "(27.180000,88.400000,27.500000,88.700000)" in q  # south,west,north,east


def test_roads_and_buildings():
    els = [
        {"type": "way", "id": 1, "tags": {"highway": "primary", "bridge": "yes", "name": "Teesta Bridge"},
         "geometry": [{"lat": 27.2, "lon": 88.5}, {"lat": 27.21, "lon": 88.51}]},
        {"type": "way", "id": 2, "tags": {"highway": "track"}, "geometry": [{"lat": 27.2, "lon": 88.5}]},  # 1 point
    ]
    f = to_features("roads", els)
    assert len(f) == 1 and f[0]["properties"]["@osmId"] == "way/1" and f[0]["properties"]["bridge"] == "yes"
    assert f[0]["geometry"] == {"type": "LineString", "coordinates": [[88.5, 27.2], [88.51, 27.21]]}
    ring = [{"lat": 0, "lon": 0}, {"lat": 0, "lon": 1}, {"lat": 1, "lon": 1}, {"lat": 0, "lon": 0}]
    open_ring = ring[:-1]
    b = to_features("buildings", [{"type": "way", "id": 5, "tags": {"building": "yes"}, "geometry": ring},
                                  {"type": "way", "id": 6, "tags": {"building": "yes"}, "geometry": open_ring}])
    assert [x["properties"]["@osmId"] for x in b] == ["way/5"] and b[0]["geometry"]["type"] == "Polygon"


def test_hospitals_nodes_and_way_centers_deduplicated():
    els = [{"type": "node", "id": 9, "lat": 27.3, "lon": 88.6, "tags": {"amenity": "hospital", "name": "STNM"}},
           {"type": "way", "id": 10, "center": {"lat": 27.31, "lon": 88.61}, "tags": {"healthcare": "clinic"}},
           {"type": "node", "id": 9, "lat": 27.3, "lon": 88.6, "tags": {"amenity": "hospital"}}]  # matched twice
    f = to_features("hospitals", els)
    assert [x["properties"]["@osmId"] for x in f] == ["node/9", "way/10"]
    assert all(x["geometry"]["type"] == "Point" for x in f)


def test_settlements_nodes_only():
    f = to_features("settlements", [{"type": "node", "id": 3, "lat": 27.2, "lon": 88.5, "tags": {"place": "village", "name": "Singtam"}}])
    assert f[0]["geometry"]["coordinates"] == [88.5, 27.2] and f[0]["properties"]["name"] == "Singtam"

def test_animal_hospitals_and_dental_clinics_are_not_destinations():
    assert not is_human_health_facility({"amenity": "hospital", "name": "GOVERNMENT VETERINARY HOSPITAL"})
    assert not is_human_health_facility({"amenity": "clinic", "name": "Neo Dental Clinic"})
    assert not is_human_health_facility({"amenity": "veterinary"})
    assert not is_human_health_facility({"healthcare": "clinic", "healthcare:speciality": "dentist"})
    assert is_human_health_facility({"amenity": "hospital", "name": "District Hospital Uttarkashi"})
    assert is_human_health_facility({"amenity": "clinic"})
