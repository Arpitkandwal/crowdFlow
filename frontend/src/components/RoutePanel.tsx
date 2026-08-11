import { useState } from "react";
import type { RouteRecommendation, VenueGraphDocument } from "../types";

interface Props {
  venue: VenueGraphDocument;
  onRequestRoute: (input: {
    origin_node_id: string;
    destination_node_id?: string;
    route_kind?: "congestion" | "emergency_evacuation";
  }) => Promise<{ available: boolean; routes: RouteRecommendation[]; no_route?: { reason: string } }>;
}

export function RoutePanel({ venue, onRequestRoute }: Props) {
  const [origin, setOrigin] = useState(venue.nodes[0]?.id ?? "");
  const [destination, setDestination] = useState(venue.nodes[venue.nodes.length - 1]?.id ?? "");
  const [kind, setKind] = useState<"congestion" | "emergency_evacuation">("congestion");
  const [result, setResult] = useState<RouteRecommendation | null>(null);
  const [noRouteReason, setNoRouteReason] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <div className="route-panel">
      <div className="sim-fields">
        <label>
          Origin
          <select value={origin} onChange={(e) => setOrigin(e.target.value)}>
            {venue.nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name}
              </option>
            ))}
          </select>
        </label>
        {kind === "congestion" && (
          <label>
            Destination
            <select value={destination} onChange={(e) => setDestination(e.target.value)}>
              {venue.nodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Route type
          <select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
            <option value="congestion">Normal congestion routing</option>
            <option value="emergency_evacuation">Emergency evacuation routing</option>
          </select>
        </label>
      </div>
      <button
        disabled={busy || !origin}
        onClick={async () => {
          setBusy(true);
          setNoRouteReason(null);
          setResult(null);
          try {
            const response = await onRequestRoute({
              origin_node_id: origin,
              destination_node_id: kind === "congestion" ? destination : undefined,
              route_kind: kind,
            });
            if (response.available) {
              setResult(response.routes[0]);
            } else {
              setNoRouteReason(response.no_route?.reason ?? "No route available.");
            }
          } finally {
            setBusy(false);
          }
        }}
      >
        {kind === "emergency_evacuation" ? "Compute evacuation route" : "Recommend route"}
      </button>

      {result && (
        <div className="route-result">
          <span className="rec-label">Recommended</span>
          <p>{result.explanation}</p>
          <p>
            Distance: {result.estimated_distance_meters.toFixed(0)}m · Time:{" "}
            {result.estimated_time_seconds.toFixed(0)}s · Confidence: {(result.confidence * 100).toFixed(0)}%
          </p>
          <p className="route-disclaimer">
            This is a recommendation, not a guarantee of safety, and requires operator approval before
            any public-facing display or action.
          </p>
        </div>
      )}
      {noRouteReason && (
        <div className="route-no-route">
          <strong>No route available.</strong> {noRouteReason} Manual operator intervention is
          recommended.
        </div>
      )}
    </div>
  );
}
