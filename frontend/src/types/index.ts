export type RiskLevel = "low" | "medium" | "high" | "critical";
export type DataQuality = "good" | "degraded" | "stale" | "unavailable";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";
export type ActionType =
  | "deploy_staff"
  | "open_route"
  | "restrict_route"
  | "slow_inflow"
  | "display_message"
  | "request_manual_verification"
  | "no_action";
export type Priority = "low" | "medium" | "high" | "critical";
export type RouteKind = "congestion" | "emergency_evacuation";

export interface VenueNode {
  id: string;
  name: string;
  type: string;
  x: number;
  y: number;
  capacity_per_minute: number;
  is_emergency_exit: boolean;
  is_open: boolean;
  metadata?: Record<string, unknown> | null;
}

export interface VenueEdge {
  id: string;
  from_node: string;
  to_node: string;
  length_meters: number;
  width_meters: number;
  maximum_people: number;
  walking_speed_mps: number;
  is_open: boolean;
  is_bidirectional: boolean;
  is_emergency_route: boolean;
  is_blocked: boolean;
}

export interface VenueGraphDocument {
  venue_id: string;
  name: string;
  nodes: VenueNode[];
  edges: VenueEdge[];
}

export interface ZoneState {
  zone_id: string;
  estimated_people: number;
  area_square_meters: number;
  density_people_per_square_meter: number;
  inflow_people_per_minute: number;
  outflow_people_per_minute: number;
  average_speed_mps: number;
  dominant_direction: number | null;
  risk_level: RiskLevel;
  confidence: number;
  timestamp: string;
  data_quality: DataQuality;
  contributing_factors: string[];
  recommended_verification: string | null;
}

export interface RouteRecommendation {
  origin_node_id: string;
  destination_node_id: string;
  route_node_ids: string[];
  route_edge_ids: string[];
  estimated_time_seconds: number;
  estimated_distance_meters: number;
  estimated_congestion: number;
  risk_level: RiskLevel;
  confidence: number;
  explanation: string;
  generated_at: string;
  requires_operator_approval: boolean;
  route_kind: RouteKind;
}

export interface OperatorAction {
  id: string;
  action_type: ActionType;
  target_zone_id: string | null;
  target_node_id: string | null;
  target_edge_id: string | null;
  priority: Priority;
  reason: string;
  confidence: number;
  approval_status: ApprovalStatus;
  created_at: string;
  approved_by: string | null;
  approval_note: string | null;
  decided_at: string | null;
  detected_summary: string;
  supporting_data: string[];
  expected_effect: string;
  operator_should_verify: string;
}

export interface WsEnvelope<T = unknown> {
  event_type: string;
  timestamp: string;
  venue_id: string;
  data_quality: string;
  model_version: string;
  payload: T;
}
