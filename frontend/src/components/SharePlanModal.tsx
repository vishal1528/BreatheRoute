import { useState } from "react";
import { formatAqiBandLabel } from "./AQIBanner";
import type { TranslationDict } from "../i18n";
import { generatePlanCard } from "../services/api";
import type { DailyPlanResponse, Language } from "../types/api";

interface SharePlanModalProps {
  plan: DailyPlanResponse;
  language: Language;
  t: TranslationDict;
  onClose: () => void;
}

export function SharePlanModal({ plan, language, t, onClose }: SharePlanModalProps) {
  const [copied, setCopied] = useState(false);
  const [cardDataUrl, setCardDataUrl] = useState<string | null>(null);
  const [loadingCard, setLoadingCard] = useState(false);

  const handleCopyWhatsApp = async () => {
    try {
      await navigator.clipboard.writeText(plan.whatsapp_summary);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  };

  const handleGenerateCard = async () => {
    setLoadingCard(true);
    try {
      const card = await generatePlanCard({
        location: plan.aqi_data.location_name,
        aqi: plan.aqi_data.aqi,
        headline: plan.headline,
        top_actions: plan.routine.map((r) => `${r.time_window}: ${r.title}`),
        impact_summary: `~${plan.total_estimated_exposure_reduction_pct}% exposure drop | ${plan.total_co2_saved_kg_per_week} kg CO2/wk saved`,
        language,
      });
      const dataUrl = `data:${card.mime_type};base64,${card.image_base64}`;
      setCardDataUrl(dataUrl);

      const link = document.createElement("a");
      link.href = dataUrl;
      link.download = "breatheroute-clean-air-plan.png";
      link.click();
    } finally {
      setLoadingCard(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="share-title">
      <div className="modal-card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "0.5rem",
          }}
        >
          <h2 id="share-title" style={{ margin: 0, fontSize: "1.2rem" }}>
            {t.share.title}
          </h2>
          <button type="button" className="btn btn-secondary no-print" onClick={onClose}>
            {t.share.closeBtn}
          </button>
        </div>

        <div className="printable-plan-card">
          <div style={{ fontWeight: 800, color: "var(--theme-accent)" }}>
            {plan.aqi_data.location_name} · AQI {plan.aqi_data.aqi} ·{" "}
            {formatAqiBandLabel(plan.aqi_data, language)}
          </div>
          <p style={{ margin: "0.35rem 0", fontWeight: 600 }}>{plan.headline}</p>
          <ul style={{ paddingLeft: "1.2rem", margin: "0.5rem 0" }}>
            {plan.routine.map((r) => (
              <li key={r.time_window}>
                <strong>{r.time_window}:</strong> {r.title} — {r.guidance}
              </li>
            ))}
          </ul>
          <p style={{ margin: "0.4rem 0", fontWeight: 700 }}>
            Impact: ~{plan.total_estimated_exposure_reduction_pct}% exposure drop |{" "}
            {plan.total_co2_saved_kg_per_week} kg CO₂/week saved
          </p>
          <p style={{ margin: "0.5rem 0 0", fontSize: "0.85rem", color: "var(--theme-muted)" }}>
            {plan.tagline}
          </p>
        </div>

        <pre
          style={{
            marginTop: "0.85rem",
            padding: "0.75rem",
            backgroundColor: "var(--theme-surface-alt)",
            borderRadius: "8px",
            whiteSpace: "pre-wrap",
            fontSize: "0.85rem",
          }}
        >
          {plan.whatsapp_summary}
        </pre>

        {cardDataUrl && (
          <div style={{ marginTop: "0.75rem" }}>
            <img
              src={cardDataUrl}
              alt="BreatheRoute Clean Air Plan Shareable Card"
              style={{
                width: "100%",
                borderRadius: "10px",
                border: "1.5px solid var(--theme-border)",
              }}
            />
          </div>
        )}

        <div className="chip-row no-print">
          <button type="button" className="btn btn-primary" onClick={() => window.print()}>
            {t.share.printBtn}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void handleGenerateCard()}
            disabled={loadingCard}
          >
            {loadingCard ? t.share.generatingCard : t.share.downloadCardBtn}
          </button>
          <button type="button" className="btn btn-secondary" onClick={handleCopyWhatsApp}>
            {copied ? t.share.copied : t.share.copyWaBtn}
          </button>
        </div>
      </div>
    </div>
  );
}
