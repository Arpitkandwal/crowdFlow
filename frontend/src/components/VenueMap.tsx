import type { VenueGraphDocument, ZoneState } from "../types";
import { riskColor } from "./RiskBadge";

interface VenueMapProps {
  venue: VenueGraphDocument;
  zoneStates: Record<string, ZoneState>;
  highlightedRoute?: string[]; // node ids in route order
  selectedZoneId?: string | null;
  onSelectZone?: (zoneId: string) => void;
}

const PADDING = 40;
const SCALE = 6;

export function VenueMap({ venue, zoneStates, highlightedRoute, selectedZoneId, onSelectZone }: VenueMapProps) {
  const nodesById = Object.fromEntries(venue.nodes.map((n) => [n.id, n]));
  const width = Math.max(...venue.nodes.map((n) => n.x)) * SCALE + PADDING * 2;
  const height = Math.max(...venue.nodes.map((n) => n.y)) * SCALE + PADDING * 2;

  const toSvg = (x: number, y: number) => ({ sx: x * SCALE + PADDING, sy: y * SCALE + PADDING });

  const routeEdgeSet = new Set<string>();
  if (highlightedRoute) {
    for (let i = 0; i < highlightedRoute.length - 1; i++) {
      routeEdgeSet.add(`${highlightedRoute[i]}->${highlightedRoute[i + 1]}`);
      routeEdgeSet.add(`${highlightedRoute[i + 1]}->${highlightedRoute[i]}`);
    }
  }

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="venue-map"
      role="img"
      aria-label={`Venue map for ${venue.name}`}
    >
      {venue.edges.map((edge) => {
        const from = nodesById[edge.from_node];
        const to = nodesById[edge.to_node];
        if (!from || !to) return null;
        const a = toSvg(from.x, from.y);
        const b = toSvg(to.x, to.y);
        const isHighlighted = routeEdgeSet.has(`${edge.from_node}->${edge.to_node}`);
        const isUsable = edge.is_open && !edge.is_blocked;
        return (
          <line
            key={edge.id}
            x1={a.sx}
            y1={a.sy}
            x2={b.sx}
            y2={b.sy}
            stroke={isHighlighted ? "#1565c0" : isUsable ? "#9e9e9e" : "#e53935"}
            strokeWidth={isHighlighted ? 4 : isUsable ? 2 : 2}
            strokeDasharray={isUsable ? undefined : "4 3"}
          >
            <title>
              {edge.id}: {edge.from_node} → {edge.to_node}
              {!isUsable ? " (closed/blocked)" : ""}
            </title>
          </line>
        );
      })}
      {venue.nodes.map((node) => {
        const { sx, sy } = toSvg(node.x, node.y);
        const state = zoneStates[node.id];
        const fill = state ? riskColor(state.risk_level) : "#bdbdbd";
        const isSelected = selectedZoneId === node.id;
        return (
          <g
            key={node.id}
            transform={`translate(${sx}, ${sy})`}
            onClick={() => onSelectZone?.(node.id)}
            style={{ cursor: onSelectZone ? "pointer" : "default" }}
          >
            <circle
              r={node.is_emergency_exit ? 10 : 8}
              fill={fill}
              stroke={isSelected ? "#1565c0" : node.is_emergency_exit ? "#000" : "#555"}
              strokeWidth={isSelected ? 3 : node.is_emergency_exit ? 2 : 1}
              opacity={node.is_open ? 1 : 0.35}
            />
            <text x={12} y={4} fontSize={11} className="node-label">
              {node.name}
              {node.is_emergency_exit ? " ⛑" : ""}
            </text>
            <title>
              {node.name} ({node.type}) — {state ? `${state.risk_level} risk` : "no data"}
            </title>
          </g>
        );
      })}
    </svg>
  );
}
