/** Displays calculated exposure-reduction impact bars for plan recommendations. */

import type { TranslationDict } from "../i18n";
import type { ImpactMetric } from "../types/api";

interface ImpactExposureChipProps {
  impact?: ImpactMetric | null;
  t: TranslationDict;
}

export function ImpactExposureChip({ impact, t }: ImpactExposureChipProps) {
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
