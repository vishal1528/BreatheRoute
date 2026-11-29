import type { ThemeBand } from "../types/api";

/** Band-to-browser-theme-color mapping preserving WCAG AA contrast in light and dark modes. */
export const AQI_BAND_META_COLOR: Record<ThemeBand, { light: string; dark: string }> = {
  neutral: { light: "#334e68", dark: "#0f172a" },
  good: { light: "#0f5132", dark: "#0a1410" },
  satisfactory: { light: "#0f5e59", dark: "#0a1414" },
  moderate: { light: "#854d0e", dark: "#17130a" },
  poor: { light: "#9a3412", dark: "#180f0a" },
  very_poor: { light: "#991b1b", dark: "#180b0d" },
  severe: { light: "#6b1d4f", dark: "#160b16" },
};

/** Apply the active AQI band theme attribute and update PWA meta theme-color. */
export function applyAqiTheme(band: ThemeBand): void {
  document.documentElement.setAttribute("data-aqi-band", band);

  const isDark =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches;

  const color = isDark ? AQI_BAND_META_COLOR[band].dark : AQI_BAND_META_COLOR[band].light;
  let meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "theme-color";
    document.head.appendChild(meta);
  }
  meta.content = color;
}
