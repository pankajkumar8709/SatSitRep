"""CLI: python -m app.agents.run --event sikkim-2023-10 [--from-step map_flood]"""
from __future__ import annotations

import argparse

from app.agents.orchestrator import STEP_NAMES, run


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the SatSitRep pipeline for one event from cached or fresh data")
    ap.add_argument("--event", required=True, help="event slug, e.g. sikkim-2023-10")
    ap.add_argument("--from-step", choices=STEP_NAMES, default=None)
    a = ap.parse_args()
    run_id = run(a.event, a.from_step)
    print(f"run {run_id} complete")


if __name__ == "__main__":
    main()