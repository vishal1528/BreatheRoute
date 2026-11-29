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

export function formatRelativeUpdated(iso: string, t: TranslationDict): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return `${t.aqi.updatedAtPrefix}: ${iso}`;
  }
  const diffMin = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 60000));
  if (diffMin < 1) {
    return t.aqi.updatedJustNow;
  }
  if (diffMin < 60) {
    return t.aqi.updatedMinsAgo.replace("{n}", String(diffMin));
  }
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) {
    return t.aqi.updatedHoursAgo.replace("{n}", String(diffHours));
  }
  return `${t.aqi.updatedAtPrefix}: ${formatObservedTime(iso)}`;
}

const GAUGE_ARC_LEN = Math.PI * 72; // ~226.19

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
  const updatedText = formatRelativeUpdated(aqi.observed_at, t);
  const isDemo = aqi.source === "demo";
  const isNonLive =
    aqi.is_fallback || aqi.source === "cache" || aqi.source === "local_cache" || isDemo;

  const clampedRatio = Math.max(0, Math.min(1, aqi.aqi / 500));
  const needleAngleDeg = -90 + clampedRatio * 180;
  const activeStrokeLen = Math.round(clampedRatio * GAUGE_ARC_LEN * 10) / 10;
  const gaugeAria = t.aqi.gaugeAriaTemplate
    .replace("{aqi}", String(aqi.aqi))
    .replace("{band}", bandLabel);

  return (
    <section
      className={`aqi-banner aqi-${aqi.band}`}
      aria-live="polite"
      aria-label={`Current AQI ${aqi.aqi}, ${bandLabel}`}
    >
      <div className="aqi-gauge-wrap">
        <svg
          className="aqi-gauge-svg"
          viewBox="0 0 180 106"
          role="img"
          aria-label={gaugeAria}
        >
          <path
            d="M 18 90 A 72 72 0 0 1 162 90"
            fill="none"
            stroke="var(--theme-border)"
            strokeOpacity="0.35"
            strokeWidth="12"
            strokeLinecap="round"
          />
          <path
            d="M 18 90 A 72 72 0 0 1 162 90"
            fill="none"
            stroke="var(--theme-accent)"
            strokeWidth="12"
            strokeLinecap="round"
            strokeDasharray={`${activeStrokeLen} ${GAUGE_ARC_LEN}`}
          />
          <g className="aqi-gauge-needle" transform={`rotate(${needleAngleDeg} 90 90)`}>
            <line
              x1="90"
              y1="90"
              x2="90"
              y2="28"
              stroke="var(--theme-banner-text)"
              strokeWidth="4"
              strokeLinecap="round"
            />
          </g>
          <circle cx="90" cy="90" r="6" fill="var(--theme-banner-text)" />
        </svg>
        <div className="aqi-big-number" aria-hidden="true">
          {aqi.aqi}
        </div>
      </div>

      <div style={{ flex: 1, minWidth: "220px" }}>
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
          <span className="badge">{updatedText}</span>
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
