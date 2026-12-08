"""Spike: one small terrain-corrected S1 tile through the real request code. Checks the five bands make sense."""
import math
from datetime import datetime, timezone

import numpy as np

import app.config  # noqa: F401  (loads .env)
from app.pipeline.download import _request_tile, token

lon, lat, px = 88.50, 27.23, 256          # near Singtam, Teesta valley
dx = px * 10 / (111320 * math.cos(math.radians(lat)))
dy = px * 10 / 110574
bbox = (lon, lat, lon + dx, lat + dy)
tok = token()
print("token ok")
for role, day in (("pre", datetime(2023, 9, 25, tzinfo=timezone.utc)), ("post", datetime(2023, 10, 7, tzinfo=timezone.utc))):
    a = _request_tile(tok, bbox, px, px, day, "ASCENDING")
    vv, vh, lia, shadow, valid = a
    v = valid > 0
    def db(x, m=v):
        return 10 * np.log10(np.clip(x[m & np.isfinite(x)], 1e-6, None))
    print(f"{role}: shape={a.shape} valid={v.mean():.0%} "
          f"VV dB median={np.median(db(vv)):.1f} VH dB median={np.median(db(vh)):.1f} "
          f"LIA {np.nanmin(lia[v]):.0f}-{np.nanmax(lia[v]):.0f} deg  shadow={np.mean(shadow[v] > 0):.1%}")
