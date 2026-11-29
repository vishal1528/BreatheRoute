/** Root BreatheRoute PWA shell orchestrating the 3-step clean-air planner and Vayu assistant. */

import { Suspense, lazy, useEffect, useRef } from "react";
import { ChatAssistant } from "./components/ChatAssistant";
import { DailyPlanView } from "./components/DailyPlanView";
import { LocationPicker } from "./components/LocationPicker";
import { OnboardingForm } from "./components/OnboardingForm";
import { SharePlanModal } from "./components/SharePlanModal";
import { PlanSkeletonView } from "./components/SkeletonCards";
import { useCleanAirSession } from "./hooks/useCleanAirSession";
import { SUPPORTED_LANGUAGES } from "./i18n";
import { doesAqiMatchQuery } from "./services/storage";
import type { Language } from "./types/api";

const WeeklyPlanView = lazy(() =>
  import("./components/WeeklyPlanView").then((m) => ({ default: m.WeeklyPlanView }))
);
const VisionCheck = lazy(() =>
  import("./components/VisionCheck").then((m) => ({ default: m.VisionCheck }))
);

export function App() {
  const session = useCleanAirSession();
  const {
    step,
    setStep,
    tab,
    setTab,
    location,
    setLocation,
    profile,
    setProfile,
    aqi,
    lastCheckedOther,
    lastCheckedOtherQuery,
    plan,
    weekly,
    loadingAqi,
    loadingPlan,
    loadingWeekly,
    error,
    offline,
    shareOpen,
    setShareOpen,
    vayuOpen,
    setVayuOpen,
    vayuMessages,
    setVayuMessages,
    t,
    hasValidAqi,
    vayuStep,
    handleFetchLocation,
    handleUseOtherLocation,
    handleUseGps,
    handleGeneratePlan,
    handleGenerateWeekly,
  } = session;

  const prevStepRef = useRef(step);
  useEffect(() => {
    if (prevStepRef.current !== step) {
      prevStepRef.current = step;
      window.requestAnimationFrame(() => {
        document.querySelector<HTMLElement>("#main-content .step-heading-target")?.focus();
      });
    }
  }, [step]);

  return (
    <div className="container">
      <a href="#main-content" className="skip-link">
        {t.skipToMain}
      </a>

      <header className="topbar">
        <div className="topbar-row">
          <div>
            <h1 className="brand-title">{t.appName}</h1>
            <p className="brand-tagline">{t.tagline}</p>
          </div>
          <span className="privacy-pill">{t.privacyBadge}</span>
        </div>

        <p className="hero-question">{t.heroPrompt}</p>

        <div className="controls-bar no-print">
          <label htmlFor="lang-select">
            {t.controls.language}
            <select
              id="lang-select"
              value={profile.language}
              onChange={(e) => setProfile({ ...profile, language: e.target.value as Language })}
            >
              {SUPPORTED_LANGUAGES.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.nativeLabel}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>

      {offline && (
        <div role="status" className="alert-box">
          {t.offlineNotice}
        </div>
      )}

      <div className="step-progress no-print" aria-live="polite">
        {t.steps.progressTemplate.replace("{current}", String(step)).replace("{total}", "3")}
      </div>

      <nav className="stepper no-print" aria-label="3-step clean air workflow">
        <button
          type="button"
          className={`step-btn ${step === 1 ? "active" : ""}`}
          onClick={() => setStep(1)}
        >
          {t.steps.location}
        </button>
        <button
          type="button"
          className={`step-btn ${step === 2 ? "active" : ""}`}
          onClick={() => setStep(2)}
        >
          {t.steps.profile}
        </button>
        <button
          type="button"
          className={`step-btn ${step === 3 ? "active" : ""}`}
          disabled={!plan && (!aqi || Boolean(error))}
          onClick={() => {
            if (plan && doesAqiMatchQuery(plan.aqi_data, location)) {
              setStep(3);
            } else {
              void handleGeneratePlan();
            }
          }}
        >
          {t.steps.plan}
        </button>
      </nav>

      <main id="main-content" tabIndex={-1}>
        <div role="status" aria-live="polite" className="sr-only">
          {loadingAqi ? t.loading.checkingAir : loadingPlan ? t.loading.buildingPlan : ""}
        </div>

        {step !== 1 && error && (
          <div role="alert" className="alert-box" style={{ marginBottom: "0.75rem" }}>
            {error}
          </div>
        )}

        {loadingPlan ? (
          <PlanSkeletonView label={t.loading.buildingPlan} />
        ) : (
          <>
            {step === 1 && (
              <LocationPicker
                location={location}
                aqi={aqi}
                lastCheckedOther={lastCheckedOther}
                lastCheckedOtherQuery={lastCheckedOtherQuery}
                loading={loadingAqi}
                error={error}
                language={profile.language}
                t={t}
                onLocationChange={setLocation}
                onFetchLocation={(loc, refresh) => void handleFetchLocation(loc, refresh)}
                onUseOtherLocation={handleUseOtherLocation}
                onUseGps={handleUseGps}
                onNext={() => setStep(2)}
              />
            )}

            {step === 2 && (
              <OnboardingForm
                profile={profile}
                loading={loadingPlan}
                t={t}
                onChange={setProfile}
                onBack={() => setStep(1)}
                onSubmit={() => void handleGeneratePlan()}
              />
            )}

            {step === 3 && (
              <div>
                <h2 id="plan-step-heading" tabIndex={-1} className="sr-only step-heading-target">
                  {t.steps.plan}
                </h2>
                <div className="tabs no-print" role="tablist" aria-label="Clean air views">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={tab === "today"}
                    className={`tab-btn ${tab === "today" ? "active" : ""}`}
                    onClick={() => setTab("today")}
                  >
                    {t.tabs.today}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={tab === "weekly"}
                    className={`tab-btn ${tab === "weekly" ? "active" : ""}`}
                    onClick={() => setTab("weekly")}
                  >
                    {t.tabs.weekly}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={tab === "vision"}
                    className={`tab-btn ${tab === "vision" ? "active" : ""}`}
                    onClick={() => setTab("vision")}
                  >
                    {t.tabs.vision}
                  </button>
                </div>

                {tab === "today" && plan && (
                  <DailyPlanView
                    plan={plan}
                    profile={profile}
                    language={profile.language}
                    t={t}
                    onOpenShare={() => setShareOpen(true)}
                    onRetryAqi={() => void handleFetchLocation(location, true)}
                  />
                )}

                <Suspense fallback={<div className="card">Loading...</div>}>
                  {tab === "weekly" && (
                    <WeeklyPlanView
                      weekly={weekly}
                      loading={loadingWeekly}
                      t={t}
                      onGenerate={() => void handleGenerateWeekly()}
                    />
                  )}

                  {tab === "vision" && <VisionCheck location={location} profile={profile} t={t} />}
                </Suspense>
              </div>
            )}
          </>
        )}
      </main>

      {shareOpen && plan && (
        <SharePlanModal
          plan={plan}
          language={profile.language}
          t={t}
          onClose={() => setShareOpen(false)}
        />
      )}

      <ChatAssistant
        isOpen={vayuOpen}
        onOpenChange={setVayuOpen}
        currentStep={vayuStep}
        location={location}
        validAqi={hasValidAqi ? aqi : null}
        profile={profile}
        messages={vayuMessages}
        onMessagesChange={setVayuMessages}
        t={t}
      />
    </div>
  );
}

export default App;
