import type { TranslationDict } from "../i18n";
import type { AQIBand, AQIData, Language } from "../types/api";

const BAND_SYMBOL: Record<AQIBand, string> = {
  good: "●",
  satisfactory: "◐",
  moderate: "▲",
  poor: "◆",
  very_poor: "⚠",
  severe: "⛔",
};

export function formatAqiBandLabel(aqi: AQIData, language: Language): string {
  const english = aqi.band_label_en.trim();
  const rawLocalized = (
    aqi.band_labels?.[language] ?? (language === "hi" ? aqi.band_label_hi : english)
  ).trim();
  if (!rawLocalized || language === "en" || rawLocalized.toLowerCase() === english.toLowerCase()) {
    return english;
  }
  const escapedEnglish = english.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  if (new RegExp(`\\(${escapedEnglish}\\)`, "i").test(rawLocalized)) {
    return rawLocalized;
  }
  return `${rawLocalized} (${english})`;
}

export function formatAqiSourceLabel(source: AQIData["source"], t: TranslationDict): string {
  return t.aqi.sources[source] ?? source;
}

export function formatObservedTime(iso: string): string {
  try {
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return iso;
    return dt.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

interface AQIBannerProps {
  aqi: AQIData;
  language: Language;
  t: TranslationDict;
  onRetry?: () => void;
  retrying?: boolean;
}

export function AQIBanner({ aqi, language, t, onRetry, retrying = false }: AQIBannerProps) {
  const bandLabel = formatAqiBandLabel(aqi, language);
  const sourceText = formatAqiSourceLabel(aqi.source, t);
  const isDemo = aqi.source === "demo";
  const isNonLive =
    aqi.is_fallback || aqi.source === "cache" || aqi.source === "local_cache" || isDemo;

  return (
    <section
      className={`aqi-banner aqi-${aqi.band}`}
      aria-live="polite"
      aria-label={`Current AQI ${aqi.aqi}, ${bandLabel}`}
    >
      <div style={{ flex: 1 }}>
        <div style={{ fontWeight: 800, fontSize: "1.05rem" }}>{aqi.location_name}</div>
        <div className="aqi-score">
          AQI {aqi.aqi} · {BAND_SYMBOL[aqi.band]} {bandLabel}
        </div>
        <div style={{ marginTop: "0.3rem" }}>{aqi.advisory_summary}</div>
        <div className="aqi-meta">
          {aqi.pm25 !== null && (
            <span className="badge">
              {t.aqi.pm25}: {aqi.pm25} µg/m³
            </span>
          )}
          {aqi.pm10 !== null && (
            <span className="badge">
              {t.aqi.pm10}: {aqi.pm10} µg/m³
            </span>
          )}
          <span className="badge">
            {t.aqi.sourceLabel}: {sourceText}
          </span>
          {!isNonLive && <span className="badge">{t.aqi.liveBadge}</span>}
          {isDemo && <span className="badge">{t.aqi.demoBadge}</span>}
        </div>
        {isNonLive && (
          <div
            style={{
              marginTop: "0.55rem",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: "0.55rem",
              fontSize: "0.86rem",
              fontWeight: 700,
            }}
          >
            <span>
              {isDemo ? t.aqi.demoPrefix : t.aqi.estimatedPrefix} {formatObservedTime(aqi.observed_at)}
            </span>
            {onRetry && (
              <button
                type="button"
                className="btn btn-secondary no-print"
                style={{ minHeight: "36px", padding: "0.3rem 0.75rem", fontSize: "0.84rem" }}
                onClick={onRetry}
                disabled={retrying}
              >
                {retrying ? "..." : t.aqi.retryBtn}
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
