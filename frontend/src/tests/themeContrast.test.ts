import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { ThemeBand } from "../types/api";

function loadStylesCss(entryPath = "src/styles.css"): string {
  const dir = dirname(entryPath);
  return readFileSync(entryPath, "utf-8").replace(/@import\s+"([^"]+)";/g, (_match, rel: string) =>
    loadStylesCss(resolve(dir, rel))
  );
}

const BANDS: ThemeBand[] = [
  "neutral",
  "good",
  "satisfactory",
  "moderate",
  "poor",
  "very_poor",
  "severe",
];

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "").trim();
  const num = Number.parseInt(clean, 16);
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fg: string, bg: string): number {
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  const bright = Math.max(l1, l2);
  const dark = Math.min(l1, l2);
  return (bright + 0.05) / (dark + 0.05);
}

function parseBandVariables(cssBlock: string): Record<string, Record<string, string>> {
  const result: Record<string, Record<string, string>> = {};
  for (const band of BANDS) {
    const regex = new RegExp(`:root\\[data-aqi-band="${band}"\\]\\s*\\{([^}]+)\\}`, "m");
    const match = cssBlock.match(regex);
    if (!match) continue;
    const vars: Record<string, string> = {};
    for (const line of match[1].split(";")) {
      const m = line.match(/(--theme-[a-z-]+)\s*:\s*(#[0-9a-fA-F]{6})/);
      if (m) vars[m[1]] = m[2];
    }
    result[band] = vars;
  }
  return result;
}

describe("AQI-adaptive theme WCAG 2.1 AA contrast", () => {
  const cssText = loadStylesCss();
  const darkSplit = cssText.split("@media (prefers-color-scheme: dark)");
  const lightCss = darkSplit[0];
  const darkCss = darkSplit[1] || "";

  const lightThemes = parseBandVariables(lightCss);
  const darkThemes = parseBandVariables(darkCss);

  it.each(BANDS)("meets >= 4.5:1 text and >= 3:1 UI contrast in light mode for %s", (band) => {
    const v = lightThemes[band];
    expect(v).toBeDefined();
    expect(contrastRatio(v["--theme-text"], v["--theme-bg"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-text"], v["--theme-surface"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-text"], v["--theme-surface-alt"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-muted"], v["--theme-bg"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-muted"], v["--theme-surface"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-accent-contrast"], v["--theme-accent"])).toBeGreaterThanOrEqual(
      4.5
    );
    expect(contrastRatio(v["--theme-banner-text"], v["--theme-banner-bg"])).toBeGreaterThanOrEqual(
      4.5
    );
    expect(contrastRatio(v["--theme-accent"], v["--theme-surface"])).toBeGreaterThanOrEqual(3.0);
    expect(contrastRatio(v["--theme-border"], v["--theme-surface"])).toBeGreaterThanOrEqual(3.0);
    expect(contrastRatio(v["--theme-banner-border"], v["--theme-bg"])).toBeGreaterThanOrEqual(3.0);
  });

  it.each(BANDS)("meets >= 4.5:1 text and >= 3:1 UI contrast in dark mode for %s", (band) => {
    const v = darkThemes[band];
    expect(v).toBeDefined();
    expect(contrastRatio(v["--theme-text"], v["--theme-bg"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-text"], v["--theme-surface"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-text"], v["--theme-surface-alt"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-muted"], v["--theme-bg"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-muted"], v["--theme-surface"])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(v["--theme-accent-contrast"], v["--theme-accent"])).toBeGreaterThanOrEqual(
      4.5
    );
    expect(contrastRatio(v["--theme-banner-text"], v["--theme-banner-bg"])).toBeGreaterThanOrEqual(
      4.5
    );
    expect(contrastRatio(v["--theme-accent"], v["--theme-surface"])).toBeGreaterThanOrEqual(3.0);
    expect(contrastRatio(v["--theme-border"], v["--theme-surface"])).toBeGreaterThanOrEqual(3.0);
    expect(contrastRatio(v["--theme-banner-border"], v["--theme-bg"])).toBeGreaterThanOrEqual(3.0);
  });

  it("disables transitions when prefers-reduced-motion is enabled", () => {
    expect(cssText).toContain("@media (prefers-reduced-motion: reduce)");
    expect(cssText).toContain("transition: none !important");
  });
});
