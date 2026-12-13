import type { CrowdBand } from "./contracts";

export interface CrowdLevelStyle {
  band: CrowdBand;
  word: string;
  description: string;
  dotColor: string;
  textColor: string;
  bgTint: string;
  borderTint: string;
}

/**
 * Maps CPI [0, 100] to severity bands from contracts/constants.yaml:
 * [0, 30) -> low, [30, 60) -> moderate, [60, 80) -> high, [80, 100] -> critical
 */
export function cpiToBand(cpi: number | null | undefined): CrowdBand {
  const val = cpi ?? 0;
  if (val < 30) return "low";
  if (val < 60) return "moderate";
  if (val < 80) return "high";
  return "critical";
}

export function getCrowdStyle(band: CrowdBand): CrowdLevelStyle {
  switch (band) {
    case "low":
      return {
        band: "low",
        word: "Calm",
        description: "Seats likely available",
        dotColor: "#5B8C6E",
        textColor: "#3D634C",
        bgTint: "#EEF5F0",
        borderTint: "#C9DFD0",
      };
    case "moderate":
      return {
        band: "moderate",
        word: "Rising",
        description: "Moderate queue building",
        dotColor: "#C9A24B",
        textColor: "#846722",
        bgTint: "#FBF6EA",
        borderTint: "#E8D9B0",
      };
    case "high":
      return {
        band: "high",
        word: "Crowded",
        description: "Heavy demand at this stop",
        dotColor: "#C6713F",
        textColor: "#8E4B23",
        bgTint: "#FBF1EB",
        borderTint: "#E9C8B4",
      };
    case "critical":
      return {
        band: "critical",
        word: "Overcrowded",
        description: "Very high crowd pressure",
        dotColor: "#B0443C",
        textColor: "#852D27",
        bgTint: "#FAEEED",
        borderTint: "#E4BEB9",
      };
  }
}

export function formatWaitClock(totalSec: number): string {
  const clamped = Math.max(0, Math.floor(totalSec));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function formatEtaLabel(etaSec: number | null | undefined): string {
  if (etaSec == null) return "Updating";
  if (etaSec <= 45) return "Arriving now";
  const mins = Math.max(1, Math.round(etaSec / 60));
  return `${mins} min`;
}
