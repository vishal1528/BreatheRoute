import { useState } from "react";
import type { TranslationDict } from "../i18n";
import { analyzeRoomPhoto } from "../services/api";
import type { HouseholdProfile, VisionAnalysisResponse } from "../types/api";

interface VisionCheckProps {
  location: string;
  profile: HouseholdProfile;
  t: TranslationDict;
}

export function VisionCheck({ location, profile, t }: VisionCheckProps) {
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VisionAnalysisResponse | null>(null);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please select a JPEG, PNG, or WebP photo first.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await analyzeRoomPhoto({
        file,
        note,
        location,
        profile,
      });
      setResult(res);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="card" aria-labelledby="vision-heading">
      <h2 id="vision-heading" style={{ marginTop: 0 }}>
        {t.vision.heading}
      </h2>
      <p style={{ color: "var(--theme-muted)", marginTop: 0 }}>{t.vision.privacyNote}</p>

      <form onSubmit={handleAnalyze}>
        <div className="input-row">
          <label htmlFor="vision-file-input" className="skip-link">
            {t.vision.heading}
          </label>
          <input
            id="vision-file-input"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="text-input"
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "vision-error-alert" : undefined}
          />
        </div>
        <div className="input-row">
          <input
            type="text"
            maxLength={250}
            className="text-input"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t.vision.notePlaceholder}
            aria-label={t.vision.notePlaceholder}
          />
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? t.vision.analyzing : t.vision.uploadBtn}
          </button>
        </div>
      </form>

      {error && (
        <div id="vision-error-alert" role="alert" className="alert-box">
          {error}
        </div>
      )}

      {result && (
        <div style={{ marginTop: "1rem" }} aria-live="polite">
          <div className="aqi-meta" style={{ marginBottom: "0.5rem" }}>
            {result.exif_stripped && <span className="badge">{t.vision.exifBadge}</span>}
            <span className="badge">{result.scene_type}</span>
          </div>
          <p style={{ fontWeight: 700 }}>{result.summary}</p>
          <div className="grid-2">
            {result.findings.map((finding) => (
              <article
                key={finding.issue}
                style={{
                  border: "1.5px solid var(--theme-border)",
                  borderRadius: "10px",
                  padding: "0.85rem",
                }}
              >
                <span className={`badge tier-${finding.cost_tier}`}>
                  {finding.cost_tier.toUpperCase()}
                </span>
                <p style={{ margin: "0.45rem 0 0.2rem", fontWeight: 700 }}>{finding.issue}</p>
                <p style={{ margin: 0 }}>{finding.fix}</p>
              </article>
            ))}
          </div>
          <p className="disclaimer">{result.medical_disclaimer}</p>
        </div>
      )}
    </section>
  );
}
