import { useState } from "react";
import type { VenueGraphDocument } from "../types";

interface Props {
  venue: VenueGraphDocument;
  onApply: (input: {
    target_type: "node" | "edge";
    target_id: string;
    is_open?: boolean;
    is_blocked?: boolean;
    operator_id: string;
    note?: string;
  }) => Promise<void>;
}

export function ManualOverridePanel({ venue, onApply }: Props) {
  const [targetType, setTargetType] = useState<"node" | "edge">("edge");
  const [targetId, setTargetId] = useState(venue.edges[0]?.id ?? "");
  const [action, setAction] = useState<"close" | "open" | "block" | "unblock">("close");
  const [operatorId, setOperatorId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState<string | null>(null);

  const options = targetType === "node" ? venue.nodes : venue.edges;

  return (
    <div className="override-panel">
      <p className="override-warning">
        Manual operator override — bypasses model recommendations. Use only for conditions you have
        personally verified (e.g. a physically blocked corridor or exit). This never issues a public
        instruction; it only changes what the routing engine will consider walkable.
      </p>
      <div className="sim-fields">
        <label>
          Target type
          <select value={targetType} onChange={(e) => {
            const t = e.target.value as "node" | "edge";
            setTargetType(t);
            setTargetId(t === "node" ? venue.nodes[0]?.id ?? "" : venue.edges[0]?.id ?? "");
          }}>
            <option value="edge">Edge (path/corridor)</option>
            <option value="node">Node (zone)</option>
          </select>
        </label>
        <label>
          Target
          <select value={targetId} onChange={(e) => setTargetId(e.target.value)}>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {"name" in o ? o.name : o.id}
              </option>
            ))}
          </select>
        </label>
        <label>
          Action
          <select value={action} onChange={(e) => setAction(e.target.value as typeof action)}>
            <option value="close">Mark closed</option>
            <option value="open">Mark open</option>
            {targetType === "edge" && <option value="block">Mark blocked</option>}
            {targetType === "edge" && <option value="unblock">Clear blocked</option>}
          </select>
        </label>
        <label>
          Operator ID
          <input value={operatorId} onChange={(e) => setOperatorId(e.target.value)} placeholder="required" />
        </label>
        <label>
          Note
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="optional" />
        </label>
      </div>
      <button
        disabled={busy || !operatorId || !targetId}
        onClick={async () => {
          setBusy(true);
          try {
            const input: Parameters<Props["onApply"]>[0] = {
              target_type: targetType,
              target_id: targetId,
              operator_id: operatorId,
              note: note || undefined,
            };
            if (action === "close") input.is_open = false;
            if (action === "open") input.is_open = true;
            if (action === "block") input.is_blocked = true;
            if (action === "unblock") input.is_blocked = false;
            await onApply(input);
            setLastResult(`Applied: ${targetType} ${targetId} → ${action}`);
          } finally {
            setBusy(false);
          }
        }}
      >
        Apply override
      </button>
      {lastResult && <p className="override-result">{lastResult}</p>}
    </div>
  );
}
