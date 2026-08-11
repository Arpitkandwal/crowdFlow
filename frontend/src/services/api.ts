import type { OperatorAction, RouteRecommendation, VenueGraphDocument, ZoneState } from "../types";

const BASE = "/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  getVenue: () => request<VenueGraphDocument>("/venue"),
  getZones: () => request<ZoneState[]>("/zones"),
  getRecommendations: (approvalStatus?: string) =>
    request<OperatorAction[]>(
      `/recommendations${approvalStatus ? `?approval_status=${approvalStatus}` : ""}`
    ),
  approve: (id: string, operatorId: string, note?: string) =>
    request<OperatorAction>(`/recommendations/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ operator_id: operatorId, note }),
    }),
  reject: (id: string, operatorId: string, note?: string) =>
    request<OperatorAction>(`/recommendations/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ operator_id: operatorId, note }),
    }),
  runSimulation: (config: {
    duration_seconds: number;
    tick_seconds: number;
    seed: number;
    sources: { node_id: string; arrival_rate_per_minute: number }[];
    destinations: { node_id: string; weight: number }[];
    closed_edge_ids?: string[];
    density_noise_std?: number;
    sensor_delay_ticks?: number;
    missing_data_probability?: number;
  }) =>
    request<{ result_summary: Record<string, unknown>; zone_states: ZoneState[]; recommendations: OperatorAction[] }>(
      "/analyze/simulated",
      { method: "POST", body: JSON.stringify(config) }
    ),
  getMetrics: () => request<Record<string, unknown>>("/metrics"),
  recommendRoute: (input: {
    origin_node_id: string;
    destination_node_id?: string;
    route_kind?: "congestion" | "emergency_evacuation";
    algorithm?: "dijkstra" | "astar";
    top_k?: number;
  }) =>
    request<{ available: boolean; routes: RouteRecommendation[]; no_route?: { reason: string } }>(
      "/routes/recommend",
      { method: "POST", body: JSON.stringify(input) }
    ),
  override: (input: {
    target_type: "node" | "edge";
    target_id: string;
    is_open?: boolean;
    is_blocked?: boolean;
    operator_id: string;
    note?: string;
  }) => request<{ applied: boolean; target_type: string; target: unknown }>("/venue/override", {
    method: "POST",
    body: JSON.stringify(input),
  }),
};
