import type { TranslationDict } from "../i18n";
import type { AQIData, HouseholdProfile, PurifierRecommendation } from "../types/api";

export type TileDecision = "yes" | "careful" | "no";

export interface GlanceTileItem {
  id: "goOutside" | "mask" | "windows" | "purifier";
  icon: string;
  question: string;
  decision: TileDecision;
  decisionLabel: string;
  reason: string;
}

export function deriveAtAGlanceTiles(
  aqi: AQIData,
  profile: HouseholdProfile,
  purifier: PurifierRecommendation,
  t: TranslationDict
): GlanceTileItem[] {
  const vulnerable =
    profile.members.includes("kids") ||
    profile.members.includes("elderly") ||
    profile.members.includes("asthma_sensitive");
  const exposedCommute =
    profile.commute_mode === "walk_cycle" || profile.commute_mode === "two_wheeler";
  const cadrText = String(purifier.recommended_cadr_m3_per_hr);

  let goDecision: TileDecision = "no";
  let goReason = t.glance.reasons.goNo;
  if (aqi.band === "good" || (aqi.band === "satisfactory" && !vulnerable)) {
    goDecision = "yes";
    goReason = t.glance.reasons.goYes;
  } else if (aqi.band === "satisfactory" || aqi.band === "moderate") {
    goDecision = "careful";
    goReason = vulnerable ? t.glance.reasons.goCarefulVuln : t.glance.reasons.goCareful;
  }

  let maskDecision: TileDecision = "yes";
  let maskReason = t.glance.reasons.maskYes;
  if (aqi.band === "good") {
    maskDecision = "no";
    maskReason = t.glance.reasons.maskNo;
  } else if (
    aqi.band === "satisfactory" ||
    (aqi.band === "moderate" && !vulnerable && !exposedCommute)
  ) {
    maskDecision = "careful";
    maskReason = t.glance.reasons.maskCareful;
  }

  let windowsDecision: TileDecision = "no";
  let windowsReason = t.glance.reasons.windowsNo;
  if (aqi.band === "good" || aqi.band === "satisfactory") {
    windowsDecision = "yes";
    windowsReason = t.glance.reasons.windowsYes;
  } else if (aqi.band === "moderate" || aqi.band === "poor") {
    windowsDecision = "careful";
    windowsReason = t.glance.reasons.windowsCareful;
  }

  let purifierDecision: TileDecision = "yes";
  let purifierReason = t.glance.reasons.purifierYes.replace("{cadr}", cadrText);
  if (aqi.band === "good") {
    purifierDecision = "no";
    purifierReason = t.glance.reasons.purifierNo;
  } else if (aqi.band === "satisfactory" || aqi.band === "moderate") {
    purifierDecision = "careful";
    purifierReason = t.glance.reasons.purifierCareful.replace("{cadr}", cadrText);
  }

  return [
    {
      id: "goOutside",
      icon: "🚶",
      question: t.glance.tiles.goOutside,
      decision: goDecision,
      decisionLabel: t.glance.status[goDecision],
      reason: goReason,
    },
    {
      id: "mask",
      icon: "😷",
      question: t.glance.tiles.mask,
      decision: maskDecision,
      decisionLabel: t.glance.status[maskDecision],
      reason: maskReason,
    },
    {
      id: "windows",
      icon: "🪟",
      question: t.glance.tiles.windows,
      decision: windowsDecision,
      decisionLabel: t.glance.status[windowsDecision],
      reason: windowsReason,
    },
    {
      id: "purifier",
      icon: "💨",
      question: t.glance.tiles.purifier,
      decision: purifierDecision,
      decisionLabel: t.glance.status[purifierDecision],
      reason: purifierReason,
    },
  ];
}

interface AtAGlanceCardProps {
  aqi: AQIData;
  profile: HouseholdProfile;
  purifier: PurifierRecommendation;
  t: TranslationDict;
}

export function AtAGlanceCard({ aqi, profile, purifier, t }: AtAGlanceCardProps) {
  const tiles = deriveAtAGlanceTiles(aqi, profile, purifier, t);

  return (
    <section className="card" aria-labelledby="at-a-glance-heading">
      <div style={{ marginBottom: "var(--space-3)" }}>
        <h3 id="at-a-glance-heading" style={{ margin: 0 }}>
          {t.glance.heading}
        </h3>
        <p style={{ margin: "0.2rem 0 0", fontSize: "0.86rem", color: "var(--theme-muted)" }}>
          {t.glance.sub}
        </p>
      </div>
      <ul
        className="glance-grid"
        aria-label={t.glance.heading}
        style={{ listStyle: "none", margin: 0, padding: 0 }}
      >
        {tiles.map((tile) => (
          <li key={tile.id} className={`glance-tile glance-${tile.decision}`}>
            <div className="glance-tile-head">
              <span className="glance-q">
                <span aria-hidden="true">{tile.icon}</span> {tile.question}
              </span>
              <span className={`badge glance-badge glance-badge-${tile.decision}`}>
                {tile.decisionLabel}
              </span>
            </div>
            <p className="glance-reason">{tile.reason}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
