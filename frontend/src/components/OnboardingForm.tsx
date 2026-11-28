import type { TranslationDict } from "../i18n";
import type {
  BudgetLevel,
  CommuteMode,
  CookingFuel,
  HomeType,
  HouseholdMember,
  HouseholdProfile,
} from "../types/api";

interface OnboardingFormProps {
  profile: HouseholdProfile;
  loading: boolean;
  t: TranslationDict;
  onChange: (next: HouseholdProfile) => void;
  onBack: () => void;
  onSubmit: () => void;
}

const MEMBER_OPTIONS: HouseholdMember[] = ["kids", "elderly", "asthma_sensitive", "pets"];
const COMMUTE_OPTIONS: CommuteMode[] = [
  "metro_bus",
  "car",
  "two_wheeler",
  "walk_cycle",
  "work_from_home",
];
const HOME_OPTIONS: HomeType[] = ["apartment", "independent_house"];
const COOKING_OPTIONS: CookingFuel[] = ["lpg", "induction", "biomass"];
const BUDGET_OPTIONS: BudgetLevel[] = ["low", "medium", "high"];

export function OnboardingForm({
  profile,
  loading,
  t,
  onChange,
  onBack,
  onSubmit,
}: OnboardingFormProps) {
  const toggleMember = (m: HouseholdMember) => {
    const exists = profile.members.includes(m);
    const members = exists ? profile.members.filter((x) => x !== m) : [...profile.members, m];
    onChange({ ...profile, members });
  };

  return (
    <section className="card" aria-labelledby="profile-heading">
      <h2 id="profile-heading" style={{ marginTop: 0 }}>
        {t.profile.heading}
      </h2>
      <p style={{ marginTop: 0, color: "var(--theme-muted)" }}>{t.profile.sub}</p>

      <div style={{ marginBottom: "1rem" }}>
        <div style={{ fontWeight: 700, marginBottom: "0.35rem" }}>{t.profile.membersLabel}</div>
        <div className="chip-row" role="group" aria-label={t.profile.membersLabel}>
          {MEMBER_OPTIONS.map((m) => {
            const selected = profile.members.includes(m);
            return (
              <button
                key={m}
                type="button"
                aria-pressed={selected}
                className={`chip ${selected ? "selected" : ""}`}
                onClick={() => toggleMember(m)}
              >
                {t.profile.members[m]}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid-2">
        <div>
          <label htmlFor="commute-select" style={{ fontWeight: 700, display: "block" }}>
            {t.profile.commuteLabel}
          </label>
          <select
            id="commute-select"
            className="select-input"
            style={{ width: "100%", marginTop: "0.3rem" }}
            value={profile.commute_mode}
            onChange={(e) =>
              onChange({ ...profile, commute_mode: e.target.value as CommuteMode })
            }
          >
            {COMMUTE_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {t.profile.commute[opt]}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="home-select" style={{ fontWeight: 700, display: "block" }}>
            {t.profile.homeLabel}
          </label>
          <select
            id="home-select"
            className="select-input"
            style={{ width: "100%", marginTop: "0.3rem" }}
            value={profile.home_type}
            onChange={(e) => onChange({ ...profile, home_type: e.target.value as HomeType })}
          >
            {HOME_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {t.profile.home[opt]}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="cooking-select" style={{ fontWeight: 700, display: "block" }}>
            {t.profile.cookingLabel}
          </label>
          <select
            id="cooking-select"
            className="select-input"
            style={{ width: "100%", marginTop: "0.3rem" }}
            value={profile.cooking_fuel}
            onChange={(e) =>
              onChange({ ...profile, cooking_fuel: e.target.value as CookingFuel })
            }
          >
            {COOKING_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {t.profile.cooking[opt]}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="budget-select" style={{ fontWeight: 700, display: "block" }}>
            {t.profile.budgetLabel}
          </label>
          <select
            id="budget-select"
            className="select-input"
            style={{ width: "100%", marginTop: "0.3rem" }}
            value={profile.budget}
            onChange={(e) => onChange({ ...profile, budget: e.target.value as BudgetLevel })}
          >
            {BUDGET_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {t.profile.budget[opt]}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div style={{ marginTop: "1rem" }}>
        <label htmlFor="room-area-input" style={{ fontWeight: 700, display: "block" }}>
          {t.profile.roomAreaLabel}: <strong>{profile.room_area_sqft} sq ft</strong>
        </label>
        <input
          id="room-area-input"
          type="range"
          min={60}
          max={600}
          step={10}
          value={profile.room_area_sqft}
          onChange={(e) => onChange({ ...profile, room_area_sqft: Number(e.target.value) })}
          style={{ width: "100%", marginTop: "0.3rem" }}
        />
      </div>

      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: "0.6rem",
          marginTop: "1.25rem",
        }}
      >
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          {t.profile.backBtn}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={onSubmit}
          disabled={loading}
        >
          {loading ? "..." : t.profile.generateBtn}
        </button>
      </div>
    </section>
  );
}
