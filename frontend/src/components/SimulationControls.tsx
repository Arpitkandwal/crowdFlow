import { useState } from "react";
import type { VenueGraphDocument } from "../types";

interface Props {
  venue: VenueGraphDocument;
  onRun: (config: {
    duration_seconds: number;
    tick_seconds: number;
    seed: number;
    sources: { node_id: string; arrival_rate_per_minute: number }[];
    destinations: { node_id: string; weight: number }[];
  }) => Promise<void>;
  running: boolean;
}

export function SimulationControls({ venue, onRun, running }: Props) {
  const gates = venue.nodes.filter((n) => n.type === "gate");
  const exits = venue.nodes.filter((n) => n.type === "exit");
  const [sourceId, setSourceId] = useState(gates[0]?.id ?? venue.nodes[0]?.id ?? "");
  const [destId, setDestId] = useState(exits[0]?.id ?? venue.nodes[venue.nodes.length - 1]?.id ?? "");
  const [arrivalRate, setArrivalRate] = useState(240);
  const [seed, setSeed] = useState(42);

  return (
    <div className="sim-controls">
      <span className="sim-only-badge">Simulation only</span>
      <div className="sim-fields">
        <label>
          Source
          <select value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
            {venue.nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Destination
          <select value={destId} onChange={(e) => setDestId(e.target.value)}>
            {venue.nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Arrival rate (people/min)
          <input
            type="number"
            min={0}
            value={arrivalRate}
            onChange={(e) => setArrivalRate(Number(e.target.value))}
          />
        </label>
        <label>
          Seed
          <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
        </label>
      </div>
      <button
        disabled={running || !sourceId || !destId}
        onClick={() =>
          onRun({
            duration_seconds: 120,
            tick_seconds: 5,
            seed,
            sources: [{ node_id: sourceId, arrival_rate_per_minute: arrivalRate }],
            destinations: [{ node_id: destId, weight: 1.0 }],
          })
        }
      >
        {running ? "Running simulation…" : "Run synthetic crowd simulation"}
      </button>
    </div>
  );
}
