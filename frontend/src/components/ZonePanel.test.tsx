import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ZonePanel } from "./ZonePanel";
import type { ZoneState } from "../types";

function zone(overrides: Partial<ZoneState> = {}): ZoneState {
  return {
    zone_id: "zone-a",
    estimated_people: 10,
    area_square_meters: 5,
    density_people_per_square_meter: 2,
    inflow_people_per_minute: 1,
    outflow_people_per_minute: 1,
    average_speed_mps: 1,
    dominant_direction: null,
    risk_level: "medium",
    confidence: 0.8,
    timestamp: new Date().toISOString(),
    data_quality: "good",
    contributing_factors: ["density 2.00 people/m^2"],
    recommended_verification: null,
    ...overrides,
  };
}

describe("ZonePanel", () => {
  it("shows an empty state with no zones", () => {
    render(<ZonePanel zoneStates={[]} />);
    expect(screen.getByText(/No zone data yet/)).toBeInTheDocument();
  });

  it("sorts zones by density, most congested first", () => {
    const low = zone({ zone_id: "low-density", density_people_per_square_meter: 0.5 });
    const high = zone({ zone_id: "high-density", density_people_per_square_meter: 4.0 });
    render(<ZonePanel zoneStates={[low, high]} />);
    const rows = screen.getAllByText(/-density/);
    expect(rows[0]).toHaveTextContent("high-density");
    expect(rows[1]).toHaveTextContent("low-density");
  });

  it("shows the recommended verification step when present", () => {
    render(<ZonePanel zoneStates={[zone({ recommended_verification: "Check zone in person." })]} />);
    expect(screen.getByText(/Check zone in person\./)).toBeInTheDocument();
  });

  it("calls onSelectZone when a zone row is clicked", async () => {
    const { default: userEvent } = await import("@testing-library/user-event");
    const user = userEvent.setup();
    let selected: string | null = null;
    render(<ZonePanel zoneStates={[zone()]} onSelectZone={(id) => (selected = id)} />);
    await user.click(screen.getByText("zone-a"));
    expect(selected).toBe("zone-a");
  });
});
