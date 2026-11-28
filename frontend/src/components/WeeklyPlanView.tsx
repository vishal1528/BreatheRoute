import type { TranslationDict } from "../i18n";
import type { WeeklyPlanResponse } from "../types/api";

interface WeeklyPlanViewProps {
  weekly: WeeklyPlanResponse | null;
  loading: boolean;
  t: TranslationDict;
  onGenerate: () => void;
}

export function WeeklyPlanView({ weekly, loading, t, onGenerate }: WeeklyPlanViewProps) {
  return (
    <section className="card" aria-labelledby="weekly-heading">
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
          <h2 id="weekly-heading" style={{ margin: 0 }}>
            {t.weekly.heading}
          </h2>
          <p style={{ margin: "0.25rem 0 0", color: "var(--theme-muted)" }}>{t.weekly.sub}</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={onGenerate} disabled={loading}>
          {loading ? "..." : t.weekly.loadBtn}
        </button>
      </div>

      {weekly && (
        <div style={{ marginTop: "1rem" }}>
          <div className="citation-box citation-kb" style={{ marginBottom: "1rem" }}>
            <strong>{t.weekly.plannerStepsTitle}:</strong>
            <ol style={{ margin: "0.35rem 0 0", paddingLeft: "1.25rem" }}>
              {weekly.planner_steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </div>

          <div className="grid-2">
            {weekly.days.map((day) => (
              <article
                key={day.date}
                style={{
                  border: "1px solid var(--theme-border)",
                  borderRadius: "10px",
                  padding: "0.85rem",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <strong>
                    {day.day_label} ({day.date})
                  </strong>
                  <span className="badge">AQI {day.expected_aqi}</span>
                </div>
                <p style={{ margin: "0.4rem 0 0.25rem", fontWeight: 600 }}>{day.key_focus}</p>
                <p style={{ margin: "0.2rem 0", fontSize: "0.88rem" }}>
                  Commute: {day.commute_plan}
                </p>
                <p style={{ margin: "0.2rem 0", fontSize: "0.88rem" }}>
                  Ventilation: {day.indoor_window}
                </p>
                <div className="impact-chip">{day.impact_summary}</div>
              </article>
            ))}
          </div>

          <p className="disclaimer">{weekly.medical_disclaimer}</p>
        </div>
      )}
    </section>
  );
}
