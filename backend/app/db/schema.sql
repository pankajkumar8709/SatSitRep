CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE events (
  id SERIAL PRIMARY KEY,
  slug TEXT UNIQUE NOT NULL,            -- sikkim-2023-10, himachal-2023-07
  name TEXT NOT NULL,
  name_hi TEXT,
  region TEXT,
  event_date DATE NOT NULL,
  bbox GEOMETRY(Polygon, 4326) NOT NULL,
  routing_bbox GEOMETRY(Polygon, 4326), -- bbox buffered 15 km for roads and hospitals
  status TEXT DEFAULT 'ready',          -- ready, running, failed
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE scenes (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  sensor TEXT NOT NULL,                 -- S1 or S2
  role TEXT NOT NULL,                   -- pre or post
  acquired_at TIMESTAMPTZ NOT NULL,
  relative_orbit INT,
  direction TEXT,                       -- ASCENDING or DESCENDING
  product_id TEXT NOT NULL,
  selection_reason TEXT                  -- e.g. 'same_orbit_k1'
);

CREATE TABLE flood_extent (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,                   -- flood or debris_candidate
  confidence TEXT NOT NULL,             -- high, medium, low
  area_km2 NUMERIC NOT NULL,
  method TEXT NOT NULL DEFAULT 'baseline', -- baseline or unet
  geom GEOMETRY(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE roads (                    -- one row per noded edge
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  osm_id BIGINT, name TEXT,
  road_class TEXT, length_m NUMERIC NOT NULL,
  speed_kph NUMERIC, travel_min NUMERIC,
  oneway BOOLEAN DEFAULT false,
  source_node BIGINT, target_node BIGINT,
  is_bridge BOOLEAN DEFAULT false,
  bridge_status TEXT,                   -- NULL, operational, likely_impacted
  flooded BOOLEAN DEFAULT false,        -- intersects high or medium flood
  flood_conf TEXT,                      -- high, medium, low, NULL
  geom GEOMETRY(LineString, 4326) NOT NULL
);

CREATE TABLE buildings (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  osm_id BIGINT,
  affected BOOLEAN DEFAULT false,
  flood_conf TEXT,
  geom GEOMETRY(Polygon, 4326) NOT NULL
);

CREATE TABLE settlements (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  osm_id BIGINT, name TEXT, name_hi TEXT,
  place_type TEXT,
  building_count INT DEFAULT 0,         -- buildings within 500 m of the place node
  snapped_node BIGINT,                  -- NULL means no_road_data
  geom GEOMETRY(Point, 4326) NOT NULL
);

CREATE TABLE hospitals (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  osm_id BIGINT, name TEXT, facility_type TEXT,
  snapped_node BIGINT,
  geom GEOMETRY(Point, 4326) NOT NULL
);

CREATE TABLE reachability (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  settlement_id INT REFERENCES settlements(id) ON DELETE CASCADE,
  hospital_id INT REFERENCES hospitals(id),   -- nearest hospital pre-event
  pre_minutes NUMERIC,
  post_minutes NUMERIC,                 -- NULL means unreachable
  status TEXT NOT NULL,                 -- ok, delayed, unreachable, no_road_data, no_pre_access
  broken_route GEOMETRY(MultiLineString, 4326)  -- pre-event route; flooded pieces are flagged by roads.flooded
);

CREATE TABLE bridge_criticality (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  osm_way_id BIGINT,
  name TEXT,
  road_ids INT[] NOT NULL,              -- pieces that make up this bridge
  people_isolated INT NOT NULL,         -- building-count proxy, pre-graph single removal
  settlements_isolated INT NOT NULL,
  people_restorable INT,                -- only for likely_impacted bridges
  bridge_status TEXT NOT NULL,          -- operational, likely_impacted
  rank INT NOT NULL,
  geom GEOMETRY(MultiLineString, 4326) NOT NULL
);

CREATE TABLE reference_confirmations (  -- the only way a bridge may be shown as destroyed
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  osm_way_id BIGINT NOT NULL,
  source TEXT NOT NULL,                 -- e.g. a news or agency URL, or EMS code
  confirmed_at DATE
);

CREATE TABLE validation_runs (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  reference_name TEXT NOT NULL,         -- 'Copernicus EMS <code>' or 'Optical water mask (S2)'
  reference_date DATE,
  iou NUMERIC, precision NUMERIC, recall NUMERIC, f1 NUMERIC,
  failure_note TEXT,
  reference_geom GEOMETRY(MultiPolygon, 4326),
  failure_geom GEOMETRY(MultiPolygon, 4326)
);

CREATE TABLE runs (                     -- pipeline runs (P1 live runs and local seeds)
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  status TEXT NOT NULL,                 -- queued, running, done, failed
  started_at TIMESTAMPTZ DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE TABLE agent_events (             -- timeline shown in the UI
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  run_id INT REFERENCES runs(id) ON DELETE CASCADE,
  agent TEXT NOT NULL,                  -- orchestrator, data, mapping, network, copilot
  step TEXT NOT NULL,                   -- find_scenes, download, map_flood, impact, network, done
  status TEXT NOT NULL,                 -- started, ok, retry, failed
  message TEXT,
  duration_ms INT,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE query_log (
  id SERIAL PRIMARY KEY,
  event_id INT,
  question TEXT, lang TEXT,
  purpose TEXT,
  sql TEXT NOT NULL,
  result JSONB NOT NULL,                -- {columns:[], rows:[[...]], row_count:n}
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE answer_cache (
  event_id INT, question_norm TEXT, lang TEXT,
  response JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (event_id, question_norm, lang)
);

CREATE TABLE sitreps (
  id SERIAL PRIMARY KEY,
  event_id INT REFERENCES events(id) ON DELETE CASCADE,
  lang TEXT NOT NULL,
  query_ids INT[],
  created_at TIMESTAMPTZ DEFAULT now()
);                                      -- PDFs are generated on request, not stored

CREATE INDEX ON flood_extent USING GIST (geom);
CREATE INDEX ON roads USING GIST (geom);
CREATE INDEX ON buildings USING GIST (geom);
CREATE INDEX ON settlements USING GIST (geom);
CREATE INDEX ON hospitals USING GIST (geom);
CREATE INDEX ON roads (event_id, flooded);
CREATE INDEX ON buildings (event_id, affected);
CREATE INDEX ON bridge_criticality (event_id, rank);
CREATE INDEX ON reachability (event_id, status);


CREATE VIEW v_event_stats AS
SELECT e.id AS event_id,
  (SELECT COALESCE(ROUND(SUM(area_km2)::numeric, 3),0) FROM flood_extent f
     WHERE f.event_id=e.id AND f.kind='flood' AND f.confidence IN ('high','medium')) AS flooded_km2,
  (SELECT COALESCE(ROUND((SUM(length_m)/1000)::numeric, 3),0) FROM roads r
     WHERE r.event_id=e.id AND r.flooded) AS damaged_road_km,
  (SELECT COUNT(*) FROM buildings b WHERE b.event_id=e.id AND b.affected) AS affected_buildings,
  (SELECT COUNT(DISTINCT osm_id) FROM roads r
     WHERE r.event_id=e.id AND r.is_bridge AND r.flooded) AS flooded_bridges,
  (SELECT COUNT(*) FROM reachability x WHERE x.event_id=e.id AND x.status='unreachable') AS unreachable_settlements,
  (SELECT COUNT(*) FROM reachability x WHERE x.event_id=e.id AND x.status='delayed') AS delayed_settlements
FROM events e WHERE e.id = current_setting('app.event_id')::int;

CREATE VIEW v_flood_extent AS
SELECT event_id, kind, confidence, method, area_km2 FROM flood_extent
WHERE event_id = current_setting('app.event_id')::int;

CREATE VIEW v_roads AS
SELECT id AS road_id, event_id, osm_id, name, road_class, ROUND(length_m::numeric,0) AS length_m,
  is_bridge, bridge_status, flooded, flood_conf
FROM roads WHERE event_id = current_setting('app.event_id')::int;

CREATE VIEW v_buildings AS
SELECT event_id, affected, flood_conf, COUNT(*) AS building_count
FROM buildings WHERE event_id = current_setting('app.event_id')::int
GROUP BY event_id, affected, flood_conf;

CREATE VIEW v_settlements AS
SELECT s.id AS settlement_id, s.event_id, s.name, s.name_hi, s.place_type, s.building_count,
  r.status, r.pre_minutes, r.post_minutes, h.name AS nearest_hospital,
  ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat
FROM settlements s
LEFT JOIN reachability r ON r.settlement_id = s.id
LEFT JOIN hospitals h ON h.id = r.hospital_id
WHERE s.event_id = current_setting('app.event_id')::int;

CREATE VIEW v_bridges AS
SELECT b.id AS bridge_id, b.event_id, b.rank, b.name, b.osm_way_id,
  CASE WHEN EXISTS (SELECT 1 FROM reference_confirmations c
                    WHERE c.event_id=b.event_id AND c.osm_way_id=b.osm_way_id)
       THEN 'confirmed_destroyed' ELSE b.bridge_status END AS bridge_status,
  b.people_isolated, b.settlements_isolated, b.people_restorable,
  ST_X(ST_Centroid(b.geom)) AS lon, ST_Y(ST_Centroid(b.geom)) AS lat
FROM bridge_criticality b WHERE b.event_id = current_setting('app.event_id')::int;

CREATE VIEW v_hospitals AS
SELECT id AS hospital_id, event_id, name, facility_type, ST_X(geom) AS lon, ST_Y(geom) AS lat
FROM hospitals WHERE event_id = current_setting('app.event_id')::int;

CREATE VIEW v_scenes AS
SELECT event_id, sensor, role, acquired_at, relative_orbit, direction
FROM scenes WHERE event_id = current_setting('app.event_id')::int;

CREATE VIEW v_validation AS
SELECT event_id, reference_name, reference_date, iou, precision, recall, f1, failure_note
FROM validation_runs WHERE event_id = current_setting('app.event_id')::int;

-- Spatial questions the model may ask without raw geometry:
CREATE VIEW v_settlement_flood_distance AS
SELECT s.id AS settlement_id, s.event_id, s.name,
  ROUND(COALESCE(MIN(ST_Distance(s.geom::geography, f.geom::geography)),0)::numeric,0) AS metres_to_flood
FROM settlements s
LEFT JOIN flood_extent f ON f.event_id = s.event_id AND f.kind='flood' AND f.confidence IN ('high','medium')
WHERE s.event_id = current_setting('app.event_id')::int
GROUP BY s.id;
