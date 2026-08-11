import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { RecommendationCard } from "./RecommendationCard";
import type { OperatorAction } from "../types";

function action(overrides: Partial<OperatorAction> = {}): OperatorAction {
  return {
    id: "action-1",
    action_type: "deploy_staff",
    target_zone_id: "zone-a",
    target_node_id: null,
    target_edge_id: null,
    priority: "high",
    reason: "Risk level high at this zone.",
    confidence: 0.85,
    approval_status: "pending",
    created_at: new Date().toISOString(),
    approved_by: null,
    approval_note: null,
    decided_at: null,
    detected_summary: "Zone 'zone-a': ~40 people, risk level 'high'.",
    supporting_data: ["confidence=0.85"],
    expected_effect: "Additional staff can manage flow.",
    operator_should_verify: "Confirm staff availability.",
    ...overrides,
  };
}

describe("RecommendationCard", () => {
  it("labels the card as a Recommended action with a Detected summary", () => {
    render(<RecommendationCard action={action()} onApprove={vi.fn()} onReject={vi.fn()} />);
    expect(screen.getByText("Recommended")).toBeInTheDocument();
    expect(screen.getByText("Detected")).toBeInTheDocument();
    expect(screen.getByText(/~40 people/)).toBeInTheDocument();
  });

  it("disables approve/reject until an operator ID is entered", () => {
    render(<RecommendationCard action={action()} onApprove={vi.fn()} onReject={vi.fn()} />);
    expect(screen.getByText("Approve")).toBeDisabled();
    expect(screen.getByText("Reject")).toBeDisabled();
  });

  it("calls onApprove with the operator id and note once approved", async () => {
    const user = userEvent.setup();
    const onApprove = vi.fn().mockResolvedValue(undefined);
    render(<RecommendationCard action={action()} onApprove={onApprove} onReject={vi.fn()} />);

    await user.type(screen.getByPlaceholderText("Your operator ID"), "op-1");
    await user.type(screen.getByPlaceholderText("Optional note"), "looks right");
    await user.click(screen.getByText("Approve"));

    expect(onApprove).toHaveBeenCalledWith("action-1", "op-1", "looks right");
  });

  it("shows who approved/rejected a decided recommendation instead of the action buttons", () => {
    render(
      <RecommendationCard
        action={action({ approval_status: "approved", approved_by: "op-2", decided_at: new Date().toISOString() })}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />
    );
    expect(screen.getByText(/Approved by op-2/)).toBeInTheDocument();
    expect(screen.queryByText("Approve")).not.toBeInTheDocument();
  });
});
