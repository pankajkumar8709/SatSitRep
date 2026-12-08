"""Common ~10 m grid in EPSG:4326 for one event, with a 3x coarser 30 m twin for DEM work."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Grid:
    minx: float
    maxy: float
    dx: float
    dy: float
    width: int
    height: int

    @property
    def transform(self):  # rasterio Affine
        from rasterio.transform import from_origin
        return from_origin(self.minx, self.maxy, self.dx, self.dy)

    def coarse(self, f: int) -> "Grid":
        return Grid(self.minx, self.maxy, self.dx * f, self.dy * f, math.ceil(self.width / f), math.ceil(self.height / f))

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (self.minx, self.maxy - self.height * self.dy, self.minx + self.width * self.dx, self.maxy)


def make_grid(bbox: tuple[float, float, float, float], pixel_m: float = 10.0) -> Grid:
    minx, miny, maxx, maxy = bbox
    lat = (miny + maxy) / 2
    dy = pixel_m / 110_574.0
    dx = pixel_m / (111_320.0 * math.cos(math.radians(lat)))
    return Grid(minx, maxy, dx, dy, math.ceil((maxx - minx) / dx), math.ceil((maxy - miny) / dy))