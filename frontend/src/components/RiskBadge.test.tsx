import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DataQualityBadge, RiskBadge, riskColor } from "./RiskBadge";

describe("riskColor", () => {
  it("maps each risk level to a distinct color", () => {
    const colors = new Set([
      riskColor("low"),
      riskColor("medium"),
      riskColor("high"),
      riskColor("critical"),
    ]);
    expect(colors.size).toBe(4);
  });
});

describe("RiskBadge", () => {
  it("renders the risk level in uppercase", () => {
    render(<RiskBadge level="critical" />);
    expect(screen.getByText("CRITICAL")).toBeInTheDocument();
  });
});

describe("DataQualityBadge", () => {
  it("labels stale data explicitly", () => {
    render(<DataQualityBadge quality="stale" />);
    expect(screen.getByText("Stale data")).toBeInTheDocument();
  });

  it("labels good data as live", () => {
    render(<DataQualityBadge quality="good" />);
    expect(screen.getByText("Live data")).toBeInTheDocument();
  });

  it("labels unavailable data explicitly", () => {
    render(<DataQualityBadge quality="unavailable" />);
    expect(screen.getByText("Data unavailable")).toBeInTheDocument();
  });
});
