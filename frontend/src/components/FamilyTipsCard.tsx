/** Displays tailored one-line family protection tips for active household members. */

import type { TranslationDict } from "../i18n";
import type { AQIBand, HouseholdMember } from "../types/api";

const FAMILY_CHIP_META: Array<{ id: HouseholdMember; icon: string }> = [
  { id: "kids", icon: "👶" },
  { id: "elderly", icon: "👵" },
  { id: "asthma_sensitive", icon: "🫁" },
  { id: "pets", icon: "🐾" },
];

interface FamilyTipsCardProps {
  members: HouseholdMember[];
  band: AQIBand;
  t: TranslationDict;
}

export function FamilyTipsCard({ members, band, t }: FamilyTipsCardProps) {
  const isHighAqi = band === "poor" || band === "very_poor" || band === "severe";
  const chips = FAMILY_CHIP_META.filter((m) => members.includes(m.id)).map((m) => {
    const entry = t.familyTips.chips[m.id];
    return {
      id: m.id,
      icon: m.icon,
      label: entry.label,
      tip: isHighAqi ? entry.tipHigh : entry.tipOk,
    };
  });

  if (chips.length === 0) return null;

  return (
    <section className="card" aria-labelledby="family-tips-title">
      <h3 id="family-tips-title" style={{ marginTop: 0, marginBottom: "0.65rem" }}>
        {t.familyTips.heading}
      </h3>
      <div className="family-tips-list" role="list" aria-label={t.familyTips.heading}>
        {chips.map((chip) => (
          <div key={chip.id} className="family-tip-chip" role="listitem">
            <span className="family-tip-badge">
              <span aria-hidden="true">{chip.icon}</span> {chip.label}
            </span>
            <span className="family-tip-text">{chip.tip}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
