import { useRef, useState } from "react";
import type { TranslationDict } from "../i18n";
import { doesAqiMatchQuery } from "../services/storage";
import type { AQIData, Language } from "../types/api";
import { AQIBanner, formatObservedTime } from "./AQIBanner";
import { AQISkeletonCard } from "./SkeletonCards";

interface LocationPickerProps {
  location: string;
  aqi: AQIData | null;
  lastCheckedOther: AQIData | null;
  lastCheckedOtherQuery: string | null;
  loading: boolean;
  error: string | null;
  language: Language;
  t: TranslationDict;
  onLocationChange: (loc: string) => void;
  onFetchLocation: (loc: string, refresh?: boolean) => void;
  onUseOtherLocation: () => void;
  onUseGps: () => void;
  onNext: () => void;
}

export function LocationPicker({
  location,
  aqi,
  lastCheckedOther,
  lastCheckedOtherQuery,
  loading,
  error,
  language,
  t,
  onLocationChange,
  onFetchLocation,
  onUseOtherLocation,
  onUseGps,
  onNext,
}: LocationPickerProps) {
  const [draftLoc, setDraftLoc] = useState(location);
  const [prevLocation, setPrevLocation] = useState(location);
  const inputRef = useRef<HTMLInputElement | null>(null);

  if (location !== prevLocation) {
    setPrevLocation(location);
    setDraftLoc(location);
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = draftLoc.trim();
    if (!trimmed) {
      inputRef.current?.focus();
      return;
    }
    onLocationChange(trimmed);
    onFetchLocation(trimmed, false);
  };

  return (
    <div>
      <section className="card" aria-labelledby="loc-heading">
        <h2 id="loc-heading" tabIndex={-1} className="step-heading-target" style={{ marginTop: 0 }}>
          {t.location.heading}
        </h2>
        <p style={{ marginTop: 0, color: "var(--theme-muted)" }}>{t.location.sub}</p>

        <form onSubmit={handleSubmit} className="input-row">
          <label htmlFor="location-input" className="skip-link">
            {t.location.heading}
          </label>
          <input
            ref={inputRef}
            id="location-input"
            className="text-input"
            type="text"
            maxLength={100}
            value={draftLoc}
            onChange={(e) => setDraftLoc(e.target.value)}
            placeholder={t.location.placeholder}
            aria-label={t.location.placeholder}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "location-error-alert" : undefined}
          />
          <button type="submit" className="btn btn-secondary" disabled={loading}>
            {loading ? "..." : t.location.checkBtn}
          </button>
          <button type="button" className="btn btn-secondary" onClick={onUseGps} disabled={loading}>
            {t.location.gpsBtn}
          </button>
        </form>

        <div className="chip-row" role="group" aria-label="Quick city presets">
          {t.location.quickCities.map((city) => (
            <button
              key={city}
              type="button"
              className={`chip ${draftLoc.toLowerCase() === city.toLowerCase() ? "selected" : ""}`}
              onClick={() => {
                setDraftLoc(city);
                onLocationChange(city);
                onFetchLocation(city, false);
              }}
            >
              {city}
            </button>
          ))}
        </div>

        {error && !aqi && (
          <div
            id="location-error-alert"
            role="alert"
            className="alert-box"
            style={{ marginTop: "0.75rem" }}
          >
            <div style={{ fontWeight: 800 }}>{t.location.unavailableTitle}</div>
            <p style={{ margin: "0.25rem 0 0.6rem" }}>{error || t.location.unavailableHint}</p>
            <div className="chip-row" style={{ margin: 0 }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => onFetchLocation(draftLoc, true)}
                disabled={loading}
              >
                {t.location.retryBtn}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setDraftLoc("");
                  inputRef.current?.focus();
                }}
              >
                {t.location.pickDifferentBtn}
              </button>
            </div>
          </div>
        )}

        {error && !aqi && lastCheckedOther && (
          <div
            role="note"
            className="alert-box"
            style={{
              marginTop: "0.6rem",
              backgroundColor: "var(--theme-surface-alt)",
              color: "var(--theme-muted)",
              borderColor: "var(--theme-border)",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "0.55rem",
            }}
          >
            <span>
              {t.location.lastCheckedPrefix} <strong>{lastCheckedOther.location_name}</strong> (AQI{" "}
              {lastCheckedOther.aqi}), {formatObservedTime(lastCheckedOther.observed_at)}
            </span>
            <button type="button" className="btn btn-secondary" onClick={onUseOtherLocation}>
              {t.location.useOtherTemplate.replace(
                "{location}",
                lastCheckedOtherQuery || lastCheckedOther.location_name
              )}
            </button>
          </div>
        )}

        {error && aqi && (
          <div
            id="location-error-alert"
            role="alert"
            className="alert-box"
            style={{ marginTop: "0.75rem" }}
          >
            {error}
          </div>
        )}
      </section>

      {loading && !aqi && <AQISkeletonCard label={t.loading.checkingAir} />}

      {aqi && (
        <AQIBanner
          aqi={aqi}
          language={language}
          t={t}
          retrying={loading}
          onRetry={() => onFetchLocation(draftLoc || location, true)}
        />
      )}

      <div className="mobile-sticky-bar mobile-sticky-end">
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            const trimmed = draftLoc.trim();
            if (trimmed && trimmed !== location) {
              onLocationChange(trimmed);
            }
            onNext();
          }}
          disabled={!aqi || !doesAqiMatchQuery(aqi, draftLoc) || loading || Boolean(error)}
        >
          {t.location.nextBtn}
        </button>
      </div>
    </div>
  );
}
