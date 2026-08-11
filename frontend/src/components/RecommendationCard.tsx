import { useState } from "react";
import type { OperatorAction } from "../types";

const ACTION_LABELS: Record<string, string> = {
  deploy_staff: "Deploy staff",
  open_route: "Open alternate route",
  restrict_route: "Restrict route",
  slow_inflow: "Slow inflow",
  display_message: "Display advisory message",
  request_manual_verification: "Request manual verification",
  no_action: "No action needed",
};

interface Props {
  action: OperatorAction;
  onApprove: (id: string, operatorId: string, note?: string) => Promise<void>;
  onReject: (id: string, operatorId: string, note?: string) => Promise<void>;
}

export function RecommendationCard({ action, onApprove, onReject }: Props) {
  const [operatorId, setOperatorId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const isPending = action.approval_status === "pending";

  return (
    <div className={`rec-card priority-${action.priority}`}>
      <div className="rec-card-header">
        <span className="rec-label">Recommended</span>
        <strong>{ACTION_LABELS[action.action_type] ?? action.action_type}</strong>
        <span className={`status-pill status-${action.approval_status}`}>
          {action.approval_status === "approved" ? "Operator approved" : action.approval_status}
        </span>
      </div>

      <p className="rec-detected">
        <span className="rec-label">Detected</span> {action.detected_summary}
      </p>
      <p>
        <strong>Why:</strong> {action.reason}
      </p>
      <p>
        <strong>Expected effect:</strong> {action.expected_effect}
      </p>
      <p>
        <strong>Operator should verify:</strong> {action.operator_should_verify}
      </p>
      <p className="rec-confidence">
        Confidence: {(action.confidence * 100).toFixed(0)}% · Priority: {action.priority}
      </p>

      {!isPending && (
        <p className="rec-decided">
          {action.approval_status === "approved" ? "Approved" : "Rejected"} by{" "}
          {action.approved_by ?? "unknown"} {action.decided_at ? `at ${action.decided_at}` : ""}
          {action.approval_note ? ` — "${action.approval_note}"` : ""}
        </p>
      )}

      {isPending && (
        <div className="rec-actions">
          <input
            placeholder="Your operator ID"
            value={operatorId}
            onChange={(e) => setOperatorId(e.target.value)}
          />
          <input placeholder="Optional note" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="rec-buttons">
            <button
              disabled={busy || !operatorId}
              onClick={async () => {
                setBusy(true);
                try {
                  await onApprove(action.id, operatorId, note || undefined);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Approve
            </button>
            <button
              disabled={busy || !operatorId}
              className="reject"
              onClick={async () => {
                setBusy(true);
                try {
                  await onReject(action.id, operatorId, note || undefined);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Reject
            </button>
          </div>
          <p className="rec-disclaimer">
            This is a recommendation only — nothing is displayed to the public or acted on until an
            operator approves it here.
          </p>
        </div>
      )}
    </div>
  );
}
