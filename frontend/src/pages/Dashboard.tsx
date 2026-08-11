import { useCallback, useEffect, useState } from "react";
import { EventLog, type LogEntry } from "../components/EventLog";
import { ManualOverridePanel } from "../components/ManualOverridePanel";
import { RecommendationCard } from "../components/RecommendationCard";
import { RoutePanel } from "../components/RoutePanel";
import { SimulationControls } from "../components/SimulationControls";
import { VenueMap } from "../components/VenueMap";
import { ZonePanel } from "../components/ZonePanel";
import { useLiveUpdates } from "../hooks/useLiveUpdates";
import { api } from "../services/api";
import type { OperatorAction, VenueGraphDocument, WsEnvelope, ZoneState } from "../types";

let logCounter = 0;
function newLog(message: string): LogEntry {
  logCounter += 1;
  return { id: `log-${logCounter}`, timestamp: new Date().toISOString(), message };
}

export function Dashboard() {
  const [venue, setVenue] = useState<VenueGraphDocument | null>(null);
  const [zoneStates, setZoneStates] = useState<Record<string, ZoneState>>({});
  const [recommendations, setRecommendations] = useState<OperatorAction[]>([]);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null);
  const [highlightedRoute, setHighlightedRoute] = useState<string[] | undefined>(undefined);
  const [simRunning, setSimRunning] = useState(false);
  const [modelVersion, setModelVersion] = useState<string>("unknown");

  const addLog = useCallback((message: string) => setLogs((prev) => [...prev, newLog(message)].slice(-100)), []);

  const refreshRecommendations = useCallback(async () => {
    const recs = await api.getRecommendations();
    setRecommendations(recs);
  }, []);

  const refreshZones = useCallback(async () => {
    const zones = await api.getZones();
    const byId = Object.fromEntries(zones.map((z) => [z.zone_id, z]));
    setZoneStates(byId);
  }, []);

  useEffect(() => {
    api.getVenue().then(setVenue).catch((e) => addLog(`Failed to load venue: ${e.message}`));
    refreshZones();
    refreshRecommendations();
  }, [addLog, refreshRecommendations, refreshZones]);

  const handleWsEvent = useCallback(
    (event: WsEnvelope) => {
      setModelVersion(event.model_version);
      if (event.event_type === "snapshot") {
        const payload = event.payload as { zone_states: ZoneState[] };
        const byId = Object.fromEntries(payload.zone_states.map((z) => [z.zone_id, z]));
        setZoneStates(byId);
      } else if (event.event_type === "zone_state_update") {
        const payload = event.payload as { zone_state: ZoneState };
        setZoneStates((prev) => ({ ...prev, [payload.zone_state.zone_id]: payload.zone_state }));
        addLog(`Zone ${payload.zone_state.zone_id} updated: risk=${payload.zone_state.risk_level}`);
        refreshRecommendations();
      } else if (event.event_type === "simulation_complete") {
        addLog("Simulation completed — zone states and recommendations refreshed.");
        refreshZones();
        refreshRecommendations();
      } else if (event.event_type === "recommendation_approved") {
        addLog("A recommendation was approved by an operator.");
        refreshRecommendations();
      } else if (event.event_type === "recommendation_rejected") {
        addLog("A recommendation was rejected by an operator.");
        refreshRecommendations();
      }
    },
    [addLog, refreshRecommendations, refreshZones]
  );

  const wsStatus = useLiveUpdates(handleWsEvent);

  if (!venue) {
    return <div className="loading">Loading venue…</div>;
  }

  return (
    <div className="dashboard">
      <header className="dashboard-header">
        <h1>CrowdFlow Decision Support — {venue.name}</h1>
        <div className="header-status">
          <span className={`ws-status ws-${wsStatus}`}>
            Live connection: {wsStatus === "open" ? "connected" : wsStatus}
          </span>
          <span className="model-version">Model: {modelVersion}</span>
        </div>
      </header>

      <div className="dashboard-grid">
        <section className="panel map-panel">
          <h2>Venue map</h2>
          <VenueMap
            venue={venue}
            zoneStates={zoneStates}
            highlightedRoute={highlightedRoute}
            selectedZoneId={selectedZoneId}
            onSelectZone={setSelectedZoneId}
          />
          <div className="legend">
            <span><i style={{ background: "#2e7d32" }} /> Low</span>
            <span><i style={{ background: "#f9a825" }} /> Medium</span>
            <span><i style={{ background: "#ef6c00" }} /> High</span>
            <span><i style={{ background: "#c62828" }} /> Critical</span>
            <span><i style={{ background: "#bdbdbd" }} /> No data</span>
          </div>
        </section>

        <section className="panel">
          <h2>Zones</h2>
          <ZonePanel zoneStates={Object.values(zoneStates)} selectedZoneId={selectedZoneId} onSelectZone={setSelectedZoneId} />
        </section>

        <section className="panel">
          <h2>Simulation (demo crowd data)</h2>
          <SimulationControls
            venue={venue}
            running={simRunning}
            onRun={async (config) => {
              setSimRunning(true);
              addLog(`Running simulation seed=${config.seed}…`);
              try {
                const response = await api.runSimulation(config);
                addLog(
                  `Simulation done: ${response.result_summary.total_spawned} spawned, ` +
                    `${response.result_summary.total_completed} completed.`
                );
                await refreshZones();
                await refreshRecommendations();
              } catch (e) {
                addLog(`Simulation failed: ${(e as Error).message}`);
              } finally {
                setSimRunning(false);
              }
            }}
          />
        </section>

        <section className="panel">
          <h2>Routing</h2>
          <RoutePanel
            venue={venue}
            onRequestRoute={async (input) => {
              const response = await api.recommendRoute(input);
              if (response.available) {
                setHighlightedRoute(response.routes[0].route_node_ids);
                addLog(`Route computed: ${response.routes[0].route_node_ids.join(" → ")}`);
              } else {
                setHighlightedRoute(undefined);
                addLog(`No route available: ${response.no_route?.reason}`);
              }
              return response;
            }}
          />
        </section>

        <section className="panel recommendations-panel">
          <h2>Recommendations</h2>
          {recommendations.length === 0 && <p className="empty-state">No recommendations yet.</p>}
          {recommendations.map((action) => (
            <RecommendationCard
              key={action.id}
              action={action}
              onApprove={async (id, operatorId, note) => {
                await api.approve(id, operatorId, note);
                addLog(`Approved recommendation ${id} by ${operatorId}`);
                await refreshRecommendations();
              }}
              onReject={async (id, operatorId, note) => {
                await api.reject(id, operatorId, note);
                addLog(`Rejected recommendation ${id} by ${operatorId}`);
                await refreshRecommendations();
              }}
            />
          ))}
        </section>

        <section className="panel">
          <h2>Manual override</h2>
          <ManualOverridePanel
            venue={venue}
            onApply={async (input) => {
              await api.override(input);
              addLog(`Manual override applied by ${input.operator_id} on ${input.target_type} ${input.target_id}`);
            }}
          />
        </section>

        <section className="panel">
          <h2>Event &amp; model log</h2>
          <EventLog entries={logs} />
        </section>
      </div>
    </div>
  );
}
