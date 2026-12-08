"""Where do flood pixels go? Candidate pixels, then what each terrain gate removes (Sikkim, cached rasters)."""
import sys

import numpy as np
import rasterio

import app.config  # noqa: F401
from app.agents.common import CACHE_ROOT
from app.pipeline import flood
from app.pipeline.config import CFG

d = CACHE_ROOT / sys.argv[1]
pre, post = (rasterio.open(d / f"s1_{r}.tif").read().astype("float32") for r in ("pre", "post"))
z = np.load(d / "terrain.npz")
b, fin = {}, np.ones(pre.shape[1:], bool)
for k, a in (("pre_vv", pre[0]), ("pre_vh", pre[1]), ("post_vv", post[0]), ("post_vh", post[1])):
    b[k], ok = flood.prepare_band(a, CFG.median_px)
    fin &= ok
valid = (np.nan_to_num(pre[4]) > 0) & (np.nan_to_num(post[4]) > 0) & fin
shadow = np.maximum(np.nan_to_num(pre[3]), np.nan_to_num(post[3]))
i = flood.Inputs(**b, slope=z["slope"], hand=z["hand"], lia=np.nan_to_num(post[2]), shadow=shadow, valid=valid)
km2 = lambda m: m.sum() * 100 / 1e6  # 10 m pixels  # noqa: E731
cand, perm, dvh = flood.candidate_mask(i)
print(f"area {km2(np.ones_like(valid)):.0f} km2 | valid {valid.mean():.1%}")
print(f"permanent water (dark before and after): {km2(perm):.2f} km2")
print(f"change candidates (darker after, below water threshold): {km2(cand):.2f} km2")
gates = {"slope > 10 deg": i.slope > CFG.max_slope_deg, "HAND > 15 m": i.hand > CFG.max_hand_m,
         "radar shadow": i.shadow == 1, "layover (LIA<20 or >70)": (i.lia < CFG.lia_min) | (i.lia > CFG.lia_max), "invalid": ~i.valid}
for n, g in gates.items():
    print(f"   removed by {n:<26} {km2(cand & g):6.2f} km2  (alone)")
passed = cand & flood.terrain_gates(i)
print(f"after all gates: {km2(passed):.2f} km2 | after cleanup: {km2(flood.cleanup(passed)):.2f} km2")
print(f"slope over the whole area: median {np.median(i.slope):.0f} deg, {np.mean(i.slope <= 10):.0%} of pixels <= 10 deg")
print(f"HAND: {np.mean(i.hand <= 15):.0%} of pixels <= 15 m | HAND==999 (no drainage found): {np.mean(i.hand >= 999):.1%}")
print(f"post VH dB along low HAND (<5 m) & gentle (<10 deg): median {np.median(i.post_vh[(i.hand < 5) & (i.slope < 10)]):.1f}")



