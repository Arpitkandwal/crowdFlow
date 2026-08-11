import type { DataQuality, RiskLevel } from "../types";

const RISK_COLORS: Record<RiskLevel, string> = {
  low: "#2e7d32", // green
  medium: "#f9a825", // yellow
  high: "#ef6c00", // orange
  critical: "#c62828", // red
};

export function riskColor(level: RiskLevel): string {
  return RISK_COLORS[level];
}

export function RiskBadge({ level }: { level: RiskLevel }) {
  return (
    <span
      className="risk-badge"
      style={{ backgroundColor: riskColor(level) }}
      title={`Risk level: ${level}`}
    >
      {level.toUpperCase()}
    </span>
  );
}

export function DataQualityBadge({ quality }: { quality: DataQuality }) {
  const label =
    quality === "stale"
      ? "Stale data"
      : quality === "unavailable"
      ? "Data unavailable"
      : quality === "degraded"
      ? "Degraded data"
      : "Live data";
  const className = quality === "good" ? "quality-badge quality-good" : "quality-badge quality-warn";
  return <span className={className}>{label}</span>;
}
