import { useEffect, useState } from "react";
import type { TranslationDict } from "../i18n";
import { onSpeechStopped, speakTextSmart, stopAllSpeech } from "../services/speech";
import type {
  CostTier,
  DailyPlanResponse,
  HouseholdMember,
  HouseholdProfile,
  ImpactMetric,
  Language,
} from "../types/api";
import { AQIBanner } from "./AQIBanner";
import { AtAGlanceCard } from "./AtAGlanceCard";

const DEFAULT_PROFILE: HouseholdProfile = {
  members: [],
  commute_mode: "metro_bus",
  home_type: "apartment",
  cooking_fuel: "lpg",
  budget: "low",
  room_area_sqft: 200,
  language: "en",
};

const FAMILY_CHIP_META: Array<{ id: HouseholdMember; icon: string }> = [
  { id: "kids", icon: "👶" },
  { id: "elderly", icon: "👵" },
  { id: "asthma_sensitive", icon: "🫁" },
  { id: "pets", icon: "🐾" },
];

function ImpactExposureChip({
  impact,
  t,
}: {
  impact?: ImpactMetric | null;
  t: TranslationDict;
}) {
  if (!impact) return null;
  const pct = Math.max(0, Math.min(100, Math.round(impact.exposure_reduction_pct)));
  const after = Math.max(0, 100 - pct);
  const afterText = t.plan.impactAfterTemplate
    .replace("{after}", String(after))
    .replace("{pct}", String(pct));

  return (
    <div className="impact-chip">
      <div>
        <strong>IMPACT:</strong> {impact.summary_line}
      </div>
      {pct > 0 && (
        <div className="impact-bars" aria-label={`${t.plan.impactBefore}, ${afterText}`}>
          <div className="impact-bar-row">
            <span className="impact-bar-label">{t.plan.impactBefore}</span>
            <div className="impact-bar-track" aria-hidden="true">
              <div className="impact-bar-fill impact-bar-before" style={{ width: "100%" }} />
            </div>
          </div>
          <div className="impact-bar-row">
            <span className="impact-bar-label">{afterText}</span>
            <div className="impact-bar-track" aria-hidden="true">
              <div
                className="impact-bar-fill impact-bar-after"
                style={{ width: `${Math.max(4, after)}%` }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

interface DailyPlanViewProps {
  plan: DailyPlanResponse;
  profile?: HouseholdProfile;
  language: Language;
  t: TranslationDict;
  onOpenShare: () => void;
  onRetryAqi?: () => void;
}

export function DailyPlanView({
  plan,
  profile,
  language,
  t,
  onOpenShare,
  onRetryAqi,
}: DailyPlanViewProps) {
  const [speaking, setSpeaking] = useState(false);
  const [loadingSpeech, setLoadingSpeech] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  useEffect(() => {
    setVoiceError(null);
    setSpeaking(false);
    setLoadingSpeech(false);
    return onSpeechStopped(() => {
      setSpeaking(false);
      setLoadingSpeech(false);
    });
  }, [language, plan.headline, plan.aqi_data.location_name]);

  const tierLabel = (tier: CostTier) => {
    if (tier === "free") return t.plan.tierFree;
    if (tier === "low") return t.plan.tierLow;
    return t.plan.tierHigher;
  };

  const handleToggleSpeech = async () => {
    if (speaking || loadingSpeech) {
      stopAllSpeech();
      setSpeaking(false);
      setLoadingSpeech(false);
      return;
    }
    setVoiceError(null);
    setLoadingSpeech(true);
    // Keep spoken text concise and strictly in the active language (skip English impact footnotes).
    const text = [
      plan.headline,
      plan.vulnerable_alert || "",
      ...plan.routine.map((r) => `${r.time_window}. ${r.title}. ${r.guidance}`),
      ...plan.indoor_hacks.slice(0, 3).map((h) => `${h.title}. ${h.steps}`),
    ]
      .filter(Boolean)
      .join(" ");

    await speakTextSmart({
      text,
      language,
      unavailableMessage: t.voice.voiceUnavailable,
      onStart: () => {
        setLoadingSpeech(false);
        setSpeaking(true);
      },
      onEnd: () => {
        setLoadingSpeech(false);
        setSpeaking(false);
      },
      onUnavailable: (msg) => {
        setLoadingSpeech(false);
        setSpeaking(false);
        setVoiceError(msg);
      },
    });
  };

  const activeProfile = profile ?? DEFAULT_PROFILE;
  const isHighAqi =
    plan.aqi_data.band === "poor" ||
    plan.aqi_data.band === "very_poor" ||
    plan.aqi_data.band === "severe";
  const familyChips = FAMILY_CHIP_META.filter((m) =>
    activeProfile.members.includes(m.id)
  ).map((m) => {
    const entry = t.familyTips.chips[m.id];
    return {
      id: m.id,
      icon: m.icon,
      label: entry.label,
      tip: isHighAqi ? entry.tipHigh : entry.tipOk,
    };
  });

  return (
    <div>
      <AQIBanner aqi={plan.aqi_data} language={language} t={t} onRetry={onRetryAqi} />

      <AtAGlanceCard
        aqi={plan.aqi_data}
        profile={activeProfile}
        purifier={plan.purifier_sizing}
        t={t}
      />

      {familyChips.length > 0 && (
        <section className="card" aria-labelledby="family-tips-title">
          <h3 id="family-tips-title" style={{ marginTop: 0, marginBottom: "0.65rem" }}>
            {t.familyTips.heading}
          </h3>
          <div className="family-tips-list" role="list" aria-label={t.familyTips.heading}>
            {familyChips.map((chip) => (
              <div key={chip.id} className="family-tip-chip" role="listitem">
                <span className="family-tip-badge">
                  <span aria-hidden="true">{chip.icon}</span> {chip.label}
                </span>
                <span className="family-tip-text">{chip.tip}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="card">
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "0.75rem",
          }}
        >
          <div>
            <h2 style={{ margin: 0 }}>{plan.headline}</h2>
            <div className="aqi-meta">
              <span className="badge">{plan.generation_mode.toUpperCase()}</span>
              {plan.cache_hit && <span className="badge">{t.plan.cachedBadge}</span>}
            </div>
          </div>
          <div className="mobile-sticky-bar no-print">
            <button
              type="button"
              className="btn btn-secondary"
              aria-busy={loadingSpeech}
              aria-pressed={speaking}
              onClick={() => void handleToggleSpeech()}
            >
              {speaking ? t.plan.stopReadBtn : loadingSpeech ? "..." : t.plan.readAloudBtn}
            </button>
            <button type="button" className="btn btn-primary" onClick={onOpenShare}>
              {t.plan.shareBtn}
            </button>
          </div>
        </div>

        {voiceError && (
          <div role="status" className="alert-box" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
            {voiceError}
          </div>
        )}

        {plan.generation_mode === "rule_fallback" && (
          <div role="status" className="alert-box" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
            {t.plan.fallbackNotice}
          </div>
        )}

        <div
          className="grid-2"
          style={{
            marginTop: "1rem",
            padding: "0.85rem",
            borderRadius: "12px",
            backgroundColor: "var(--theme-surface-alt)",
          }}
        >
          <div>
            <div style={{ fontSize: "0.85rem", color: "var(--theme-muted)" }}>
              {t.plan.exposureLabel}
            </div>
            <div style={{ fontSize: "1.6rem", fontWeight: 900, color: "var(--theme-accent)" }}>
              ~{plan.total_estimated_exposure_reduction_pct}%
            </div>
          </div>
          <div>
            <div style={{ fontSize: "0.85rem", color: "var(--theme-muted)" }}>
              {t.plan.co2Label}
            </div>
            <div style={{ fontSize: "1.6rem", fontWeight: 900, color: "var(--theme-accent)" }}>
              {plan.total_co2_saved_kg_per_week} kg CO₂/wk
            </div>
          </div>
        </div>
      </div>

      {plan.vulnerable_alert && (
        <div role="status" className="alert-box">
          ⚠ {plan.vulnerable_alert}
        </div>
      )}

      <section className="card" aria-labelledby="routine-title">
        <h3 id="routine-title" style={{ marginTop: 0 }}>
          {t.plan.routineTitle}
        </h3>
        <div className="grid-2">
          {plan.routine.map((item) => (
            <article
              key={`${item.slot}-${item.time_window}`}
              style={{
                border: "1.5px solid var(--theme-border)",
                borderRadius: "10px",
                padding: "0.85rem",
              }}
            >
              <div style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--theme-muted)" }}>
                {item.time_window}
              </div>
              <h4 style={{ margin: "0.2rem 0" }}>{item.title}</h4>
              {item.priority_for_vulnerable && (
                <span className="badge" style={{ marginBottom: "0.35rem" }}>
                  ★ {t.plan.priorityTag}
                </span>
              )}
              <p style={{ margin: "0.35rem 0 0" }}>{item.guidance}</p>
              <ImpactExposureChip impact={item.impact} t={t} />
            </article>
          ))}
        </div>
      </section>

      <section className="card" aria-labelledby="hacks-title">
        <h3 id="hacks-title" style={{ marginTop: 0 }}>
          {t.plan.hacksTitle}
        </h3>
        <div className="grid-2">
          {plan.indoor_hacks.map((hack) => (
            <article
              key={hack.title}
              style={{
                border: "1.5px solid var(--theme-border)",
                borderRadius: "10px",
                padding: "0.85rem",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                <span className={`badge tier-${hack.cost_tier}`}>{tierLabel(hack.cost_tier)}</span>
                <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>
                  {hack.estimated_cost_inr}
                </span>
              </div>
              <h4 style={{ margin: "0.45rem 0 0.25rem" }}>{hack.title}</h4>
              <p style={{ margin: 0 }}>{hack.steps}</p>
              {hack.note && (
                <p style={{ margin: "0.35rem 0 0", fontSize: "0.84rem", color: "var(--theme-muted)" }}>
                  {hack.note}
                </p>
              )}
              <ImpactExposureChip impact={hack.impact} t={t} />
            </article>
          ))}
        </div>

        <div
          style={{
            marginTop: "1rem",
            padding: "0.85rem",
            backgroundColor: "var(--theme-surface-alt)",
            borderRadius: "10px",
          }}
        >
          <strong>
            {t.plan.purifierTitle} — {t.plan.cadrLabel}:{" "}
            {plan.purifier_sizing.recommended_cadr_m3_per_hr} m³/hr
          </strong>
          <p style={{ margin: "0.3rem 0 0", fontSize: "0.9rem" }}>{plan.purifier_sizing.guidance}</p>
        </div>
      </section>

      <section className="card" aria-labelledby="alts-title">
        <h3 id="alts-title" style={{ marginTop: 0 }}>
          {t.plan.alternativesTitle}
        </h3>
        <div className="grid-2">
          {plan.alternatives.map((alt) => (
            <article
              key={alt.title}
              style={{
                border: "1.5px solid var(--theme-border)",
                borderRadius: "10px",
                padding: "0.85rem",
              }}
            >
              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                <span className="badge">{alt.category}</span>
                {alt.community_level && <span className="badge">{t.plan.communityTag}</span>}
              </div>
              <h4 style={{ margin: "0.4rem 0 0.2rem" }}>{alt.title}</h4>
              <p style={{ margin: 0 }}>{alt.description}</p>
              <ImpactExposureChip impact={alt.impact} t={t} />
            </article>
          ))}
        </div>

        {plan.citations.length > 0 && (
          <div className="citation-box citation-kb">
            <strong>{t.plan.kbRefsTitle}:</strong> {plan.citations.join(" · ")}
          </div>
        )}

        {plan.search_advisories.length > 0 && (
          <div className="citation-box citation-web">
            <strong>{t.plan.advisoriesTitle}:</strong>
            <ul style={{ margin: "0.35rem 0 0", paddingLeft: "1.2rem" }}>
              {plan.search_advisories.map((adv) => (
                <li key={adv.title}>
                  <a href={adv.url} target="_blank" rel="noreferrer">
                    {adv.title}
                  </a>{" "}
                  — {adv.snippet}
                </li>
              ))}
            </ul>
          </div>
        )}

        <p className="disclaimer">{plan.medical_disclaimer}</p>
        <p className="print-footer">{plan.tagline}</p>
      </section>
    </div>
  );
}
