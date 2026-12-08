# SatSitRep

An AI situation room for flood and landslide response in the Indian Himalaya and Northeast. It turns free Sentinel-1 radar data into a 3D flood map, damaged infrastructure, settlements cut off from hospitals, a ranked list of critical bridges, and a one-page sitrep in English or Hindi.

Every number in the app comes from an executed SQL query, and each figure carries a Source chip that opens that query. The LLM writes only connective words and tokens such as `{{q12.flooded_km2}}`. The backend substitutes the values, and any answer containing a digit is rejected.

## Demo events

| Event | Area |
|---|---|
| `sikkim-2023-10` | Teesta valley, South Lhonak glacial lake outburst |
| `himachal-2023-07` | Beas valley |
| `uttarakhand-2025-08` | Dharali and Harsil |

## How it works

1. **Data agent** picks a same-orbit Sentinel-1 pre/post pair from CDSE, then fetches terrain-corrected pixels, the Copernicus 30 m DEM and an OSM snapshot.
2. **Mapping agent** detects water from the backscatter change. Terrain gates (slope, height above nearest drainage, radar shadow, layover) remove mountain-shadow false positives. Each polygon gets a confidence level.
3. **Network agent** intersects the flood with roads and buildings. It builds the road graph, finds settlements that lose hospital access, and computes a Bridge Criticality Index for every bridge.
4. **Copilot** answers questions through read-only SQL on `v_*` views, behind a SQL guard.

Bridges inside the flood mask are labelled "likely impacted", never "destroyed". "People" always means a building-count proxy.

## Stack

All free tiers, no paid services.

| Layer | Choice |
|---|---|
| Frontend | React 18, Vite, TypeScript, Tailwind, MapLibre GL, TanStack Query |
| Backend | Python 3.11, FastAPI, SQLAlchemy, sqlglot, WeasyPrint |
| Pipeline (local only) | Rasterio, GeoPandas, pysheds, igraph |
| Database | PostgreSQL 16 with PostGIS (Neon in production) |
| LLM | Groq through its OpenAI-compatible API. With no key the app runs in template mode. |
| Hosting | Vercel (frontend), Render (API, no Docker), Neon (database) |

## Run locally

Requires Python 3.11, Node 20 or newer and a PostGIS database. Copy `.env.example` to `.env` and fill in the values. Never commit `.env`.

```powershell
# API
cd backend
python -m venv .venv311 ; .venv311\Scripts\activate
pip install -r requirements-api.txt -r requirements-dev.txt
python -m app.db.seed --init
uvicorn app.api.main:app --port 8000

# Frontend
cd frontend
npm install
npm run dev          # http://localhost:5173
```

The pipeline needs the heavier set (`requirements-pipeline.txt`) and runs only on your machine:

```powershell
python -m app.agents.run --event sikkim-2023-10
```

Tests and checks:

```powershell
cd backend ; python -m pytest -q
cd frontend ; npm test -- --run ; npm run lint ; npm run build
```

## Deploy

The repo is set up for Render and Vercel, with no Docker.

- **API on Render:** `render.yaml` at the repo root is a Blueprint. Create it from the dashboard and fill in `DATABASE_URL_API`, `DATABASE_URL_COPILOT`, `GROQ_API_KEY` and `ALLOWED_ORIGINS`.
- **Frontend on Vercel:** root directory `frontend`, with `VITE_API_URL` set to the Render URL before the first build. `frontend/vercel.json` handles the build and the single-page-app rewrite.
- **Database on Neon:** the API connects with two least-privilege roles created by `python -m app.db.seed --api-role` and `--init`. Never give the owner URL to the host.
- Point UptimeRobot at `/health` every 5 minutes to keep the free tiers awake.

Render's free instance has 512 MB of RAM, so the API sets `WARM_REACH=0`. PDF export needs Pango and Devanagari fonts that Render may lack. If it fails, the API returns `PDF_UNAVAILABLE` and the HTML sitrep preview still works with the browser's Print to PDF.

## Environment variables

See `.env.example`. The main ones:

| Name | Purpose |
|---|---|
| `DATABASE_URL_API` | Read login for the deployed API |
| `DATABASE_URL_COPILOT` | `copilot_ro` login, SELECT on `v_*` views only |
| `GROQ_API_KEY`, `GROQ_MODEL` | LLM access. Empty key means template mode |
| `ALLOWED_ORIGINS` | Comma-separated frontend URLs for CORS |
| `ACCESS_CODE` | Optional. Requires header `X-Access-Code` on `/copilot/ask` |
| `WARM_REACH` | Set `0` on small hosts to skip startup precompute |
| `CLIENT_IP_HEADER` | Optional header that carries the real client IP for rate limiting |
| `VITE_API_URL` | API base URL used by the frontend build |

## Limits

- The map shows flood extent at satellite pass time, which can be days after the peak.
- OSM coverage is incomplete in remote areas.
- "People" is a building-count proxy, not a population estimate.
- Terrain gates can remove real water in steep, narrow gorges.
- This is decision support, not a certified life-safety product.

## Attribution

Contains modified Copernicus Sentinel data. Map data from OpenStreetMap contributors, OpenFreeMap, EOX Sentinel-2 cloudless (CC BY-NC-SA) and AWS Terrain Tiles.
