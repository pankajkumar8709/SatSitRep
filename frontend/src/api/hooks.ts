import { useQuery } from "@tanstack/react-query";
import { get, getLayer } from "./client";
import type { Fc, BridgeItem, CutoffItem, EventDetail, EventSummary, Health, ApiLayer, QueryRecord, RunInfo, Stats, Suggestion, Validation, AgentEvent } from "./types";

export const useEvents = () => useQuery({ queryKey: ["events"], queryFn: () => get<EventSummary[]>("/events"), staleTime: 60_000 });
export const useEvent = (slug: string) => useQuery({ queryKey: ["event", slug], queryFn: () => get<EventDetail>(`/events/${slug}`), staleTime: 300_000 });
export const useStats = (slug: string) => useQuery({ queryKey: ["stats", slug], queryFn: () => get<Stats>(`/events/${slug}/stats`), staleTime: 300_000 });
export const useCutoff = (slug: string) => useQuery({ queryKey: ["cutoff", slug], queryFn: () => get<{ query_id: number; items: CutoffItem[] }>(`/events/${slug}/cutoff`), staleTime: 300_000 });
export const useBridges = (slug: string, sort: "criticality" | "repair", limit = 10) =>
  useQuery({ queryKey: ["bridges", slug, sort, limit], queryFn: () => get<{ query_id: number; items: BridgeItem[] }>(`/events/${slug}/bridges/ranked?limit=${limit}&sort=${sort}`), staleTime: 300_000 });
export const useLayer = (slug: string, layer: ApiLayer, enabled: boolean) =>
  useQuery({ queryKey: ["layer", slug, layer], queryFn: () => getLayer(slug, layer), enabled, staleTime: 300_000 });
export const useReach = (slug: string, mode: "pre" | "post", enabled: boolean) =>
  useQuery({ queryKey: ["reach", slug, mode], queryFn: () => get<Fc>(`/events/${slug}/reach?mode=${mode}`), enabled, staleTime: 300_000 });
export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => get<Health>("/health"), refetchInterval: 60_000, retry: 1 });
export const useSuggestions = () => useQuery({ queryKey: ["suggestions"], queryFn: () => get<Suggestion[]>("/copilot/suggestions"), staleTime: Infinity });
export const useQueryRecord = (id: number | null) => useQuery({ queryKey: ["q", id], queryFn: () => get<QueryRecord>(`/queries/${id}`), enabled: id != null, staleTime: Infinity });
export const useValidation = (slug: string) => useQuery({ queryKey: ["validation", slug], queryFn: () => get<Validation>(`/events/${slug}/validation`), staleTime: 300_000 });
export const useAgentEvents = (slug: string) => useQuery({ queryKey: ["agent-events", slug], queryFn: () => get<AgentEvent[]>(`/events/${slug}/agent-events`), staleTime: 60_000 });
export const useRun = (id: number) => useQuery({ queryKey: ["run", id], queryFn: () => get<RunInfo>(`/runs/${id}`), refetchInterval: (q) => (q.state.data && ["done", "failed"].includes(q.state.data.status) ? false : 2000) });