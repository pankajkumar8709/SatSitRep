import type { FeatureCollection } from "geojson";

export interface Stats {
  query_id: number;
  flooded_km2: number;
  damaged_road_km: number;
  affected_buildings: number;
  flooded_bridges: number;
  unreachable_settlements: number;
  delayed_settlements: number;
}
export interface EventSummary {
  id: number; slug: string; name: string; name_hi: string | null; region: string | null;
  event_date: string; status: string; bbox: [number, number, number, number]; stats: Stats | null;
}
export interface Scene { sensor: string; role: "pre" | "post"; acquired_at: string; relative_orbit: number | null; direction: string | null; selection_reason: string | null }
export interface EventDetail { id: number; slug: string; name: string; name_hi: string | null; region: string | null; event_date: string; status: string; bbox: [number, number, number, number]; scenes: Scene[] }
export interface CutoffItem {
  settlement_id: number; name: string | null; name_hi: string | null; building_count: number;
  status: "unreachable" | "delayed" | "no_road_data"; pre_minutes: number | null; post_minutes: number | null;
  nearest_hospital: string | null; lon: number; lat: number; route: GeoJSON.MultiLineString | null;
}
export interface BridgeItem {
  bridge_id: number; rank: number; name: string; bridge_status: "operational" | "likely_impacted" | "confirmed_destroyed";
  people_isolated: number; settlements_isolated: number; people_restorable: number | null; lon: number; lat: number;
}
export type Segment =
  | { type: "text"; text: string }
  | { type: "figure"; value: string; unit: string; query_id: number; column: string }
  | { type: "place"; name: string; query_id: number; lon?: number; lat?: number };
export interface AskResponse { mode: "llm" | "template"; cached: boolean; query_ids: number[]; segments: Segment[] }
export interface Suggestion { key: string; en: string; hi: string }
export interface QueryRecord { id: number; purpose: string; sql: string; result: { columns: string[]; rows: unknown[][]; row_count: number }; created_at: string }
export interface Health { status: string; db: boolean; llm: "live" | "template" }
export interface AgentEvent { agent: string; step: string; status: "started" | "ok" | "retry" | "failed"; message: string | null; duration_ms: number | null; created_at: string }
export interface RunInfo { id: number; event_id: number; status: "queued" | "running" | "done" | "failed"; slug: string; events: AgentEvent[] }
export interface Validation {
  available: boolean; query_id?: number; reference_name?: string; reference_date?: string | null; iou?: number; precision?: number; recall?: number; f1?: number;
  failure_note?: string | null; failure_code?: string | null; gap_days?: number | null; reference_geom?: GeoJSON.Geometry | null; failure_geom?: GeoJSON.Geometry | null;
}
export type ApiLayer = "flood" | "roads" | "bridges" | "buildings" | "settlements" | "hospitals" | "debris";
export type LayerName = ApiLayer | "reach";
export type Fc = FeatureCollection;