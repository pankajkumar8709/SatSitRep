import pytest

from app.copilot.protocol import ProtocolError, QueryResult, format_value, has_digit, indian_group, render

R = {12: QueryResult(12, ["flooded_km2", "name", "lon", "lat", "building_count"],
                     [[42.66, "Singtam", 88.5, 27.23, 123456]])}


def test_indian_group():
    assert indian_group(123456) == "1,23,456"
    assert indian_group(999) == "999"
    assert indian_group(1000) == "1,000"
    assert indian_group(12345678) == "1,23,45,678"


def test_format_columns():
    assert format_value("flooded_km2", 42.66) == ("42.7", "km\u00b2")
    assert format_value("damaged_road_km", 3.04) == ("3.0", "km")
    assert format_value("pre_minutes", 12.4) == ("12", "min")
    assert format_value("affected_buildings", 1234) == ("1,234", "")


def test_render_tokens():
    segs = render("Area {{q12.flooded_km2}} near {{q12.rows[0].name}}.", R)
    kinds = [s["type"] for s in segs]
    assert kinds == ["text", "figure", "text", "place", "text"]
    assert segs[1]["value"] == "42.7" and segs[1]["query_id"] == 12
    assert segs[3]["lon"] == 88.5


@pytest.mark.parametrize("raw", ["Area is 42 km", "क्षेत्र \u096a\u0968", "{{q12.flooded_km2}} and 7 more", "Roughly one hundred"[:0] + "x 1"])
def test_bare_digit_rejected(raw):
    with pytest.raises(ProtocolError):
        render(raw, R)


def test_unknown_query_or_column():
    with pytest.raises(ProtocolError):
        render("{{q99.x}}", R)
    with pytest.raises(ProtocolError):
        render("{{q12.nope}}", R)


def test_trusted_allows_literal_digits():
    assert render("within 500 m: {{q12.flooded_km2}}", R, trusted=True)[0]["type"] == "text"


def test_has_digit_devanagari():
    assert has_digit("\u0967") and has_digit("1") and not has_digit("abc")

def test_dates_from_iso_strings_and_hindi_months():
    assert format_value("acquired_at", "2023-10-07T00:00:00+00:00") == ("07 Oct 2023", "")
    assert format_value("acquired_at", "2023-10-07T00:00:00+00:00", "hi") == ("07 अक्टूबर 2023", "")
    assert format_value("reference_date", "2023-09-25", "hi")[0] == "25 सितंबर 2023"
    assert format_value("name", "Singtam") == ("Singtam", "")  # non-dates untouched