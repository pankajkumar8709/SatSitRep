"""Same-orbit scene pair selection (trd.md 5.1). Pure logic is separated from the STAC call so it can be tested."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app.pipeline.config import CFG, PipelineConfig

STAC_URL = "https://stac.dataspace.copernicus.eu/v1"


class NoPairError(RuntimeError):
    code = "NO_SAME_ORBIT_PAIR"


@dataclass
class Pass:
    """All slices of one relative orbit and direction acquired on one UTC day."""
    orbit: int
    direction: str
    when: datetime
    products: list[str] = field(default_factory=list)
    geoms: list[Any] = field(default_factory=list)


@dataclass(frozen=True)
class Pair:
    pre: Pass
    post: Pass
    k: int

    @property
    def reason(self) -> str:
        return f"same_orbit_k{self.k}"


def to_passes(items: list[dict[str, Any]]) -> list[Pass]:
    """items: dicts with id, datetime (aware), orbit (int), direction (str), optional geometry."""
    by_key: dict[tuple[int, str, str], Pass] = {}
    for it in items:
        when: datetime = it["datetime"]
        key = (int(it["orbit"]), str(it["direction"]).upper(), when.strftime("%Y-%m-%d"))
        p = by_key.setdefault(key, Pass(key[0], key[1], when))
        p.products.append(it["id"])
        if it.get("geometry") is not None:
            p.geoms.append(it["geometry"])
        if when < p.when:
            p.when = when
    return sorted(by_key.values(), key=lambda p: p.when)


def pick_pair(passes: list[Pass], event_date: datetime, covers: Callable[[Pass], bool] | None = None,
              cfg: PipelineConfig = CFG) -> Pair:
    """Choose post (first pass after the event, within max_post_gap_days) and a pre pass 12*k days earlier,
    in the same relative orbit and direction. Never pairs different orbits."""
    if event_date.tzinfo is None:
        event_date = event_date.replace(tzinfo=timezone.utc)
    covers = covers or (lambda _p: True)
    tol = timedelta(days=cfg.pair_tolerance_days)
    candidates: list[tuple[timedelta, int, int, Pair]] = []
    groups: dict[tuple[int, str], list[Pass]] = {}
    for p in passes:
        groups.setdefault((p.orbit, p.direction), []).append(p)
    for (orbit, _direction), plist in groups.items():
        posts = [p for p in plist if event_date < p.when <= event_date + timedelta(days=cfg.max_post_gap_days) and covers(p)]
        if not posts:
            continue
        post = min(posts, key=lambda p: p.when)
        for k in range(1, cfg.max_k + 1):
            target = post.when - timedelta(days=cfg.repeat_days * k)
            pres = [p for p in plist if abs(p.when - target) <= tol and p.when < event_date and covers(p)]
            if pres:
                pre = min(pres, key=lambda p: abs(p.when - target))
                candidates.append((post.when - event_date, k, orbit, Pair(pre, post, k)))
                break
    if not candidates:
        raise NoPairError("No pre and post scenes from the same relative orbit and direction were found")
    candidates.sort(key=lambda c: (c[0], c[1], c[2]))
    return candidates[0][3]


def search_s1(bbox: tuple[float, float, float, float], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Query CDSE STAC for IW GRD scenes with VV and VH. Property names are verified in the Phase 1 spike."""
    from pystac_client import Client  # pipeline-only dependency

    cat = Client.open(STAC_URL)
    search = cat.search(collections=["sentinel-1-grd"], bbox=list(bbox),
                        datetime=f"{start.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end.strftime('%Y-%m-%dT%H:%M:%SZ')}", max_items=500)
    out: list[dict[str, Any]] = []
    for item in search.items():
        pr = item.properties
        pols = [str(x).upper() for x in pr.get("sar:polarizations", [])]
        if "VV" not in pols or "VH" not in pols:
            continue
        if str(pr.get("sar:instrument_mode", "IW")).upper() != "IW":
            continue
        orbit = pr.get("sat:relative_orbit")
        direction = pr.get("sat:orbit_state")
        if orbit is None or direction is None:
            continue
        out.append({"id": item.id, "datetime": item.datetime, "orbit": int(orbit), "direction": str(direction).upper(),
                    "geometry": item.geometry})
    return out


def covers_bbox_factory(bbox: tuple[float, float, float, float], min_frac: float = 0.98) -> Callable[[Pass], bool]:
    """A pass is usable if its slices together cover at least min_frac of the bbox."""
    from shapely.geometry import box, shape
    from shapely.ops import unary_union

    target = box(*bbox)

    def covers(p: Pass) -> bool:
        if not p.geoms:
            return True
        union = unary_union([shape(g) for g in p.geoms])
        return union.intersection(target).area / target.area >= min_frac

    return covers


def find_scene_pair(bbox: tuple[float, float, float, float], event_date: datetime, cfg: PipelineConfig = CFG) -> Pair:
    if event_date.tzinfo is None:
        event_date = event_date.replace(tzinfo=timezone.utc)
    start = event_date - timedelta(days=cfg.repeat_days * cfg.max_k + 2)
    end = event_date + timedelta(days=cfg.max_post_gap_days + 1)
    items = search_s1(bbox, start, end)
    return pick_pair(to_passes(items), event_date, covers_bbox_factory(bbox), cfg)