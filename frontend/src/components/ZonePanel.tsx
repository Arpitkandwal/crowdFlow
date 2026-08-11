import type { ZoneState } from "../types";
import { DataQualityBadge, RiskBadge } from "./RiskBadge";

export function ZonePanel({
  zoneStates,
  selectedZoneId,
  onSelectZone,
}: {
  zoneStates: ZoneState[];
  selectedZoneId?: string | null;
  onSelectZone?: (zoneId: string) => void;
}) {
  if (zoneStates.length === 0) {
    return <p className="empty-state">No zone data yet. Run a simulation or analyze a frame to populate this panel.</p>;
  }

  const sorted = [...zoneStates].sort((a, b) => b.density_people_per_square_meter - a.density_people_per_square_meter);

  return (
    <div className="zone-panel">
      {sorted.map((zone) => (
        <div
          key={zone.zone_id}
          className={`zone-row ${selectedZoneId === zone.zone_id ? "zone-row-selected" : ""}`}
          onClick={() => onSelectZone?.(zone.zone_id)}
        >
          <div className="zone-row-main">
            <strong>{zone.zone_id}</strong>
            <RiskBadge level={zone.risk_level} />
            <DataQualityBadge quality={zone.data_quality} />
          </div>
          <div className="zone-row-detail">
            <span>Predicted density: {zone.density_people_per_square_meter.toFixed(2)} ppl/m²</span>
            <span>~{zone.estimated_people.toFixed(0)} people</span>
            <span>Confidence: {(zone.confidence * 100).toFixed(0)}%</span>
          </div>
          {zone.contributing_factors.length > 0 && (
            <ul className="zone-factors">
              {zone.contributing_factors.map((factor, i) => (
                <li key={i}>{factor}</li>
              ))}
            </ul>
          )}
          {zone.recommended_verification && (
            <p className="zone-verify">Verify: {zone.recommended_verification}</p>
          )}
        </div>
      ))}
    </div>
  );
}
