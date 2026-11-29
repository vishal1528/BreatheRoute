import { Suspense, lazy, useEffect, useLayoutEffect, useRef, useState } from "react";
import { SUPPORTED_LANGUAGES, getTranslations } from "./i18n";
import { fetchAQI, generateDailyPlan, generateWeeklyPlan, localizeApiError } from "./services/api";
import { stopAllSpeech } from "./services/speech";
import {
  clearLastPlan,
  doesAqiMatchQuery,
  loadLastAQI,
  loadLastAQIQuery,
  loadLastPlan,
  loadLocation,
  loadMatchingFallbackAQI,
  loadMatchingSavedLiveAQI,
  loadProfile,
  saveLastAQI,
  saveLastPlan,
  saveLastSuccessfulAQI,
  saveLocation,
  saveProfile,
  validatePinInput,
} from "./services/storage";
import { applyAqiTheme } from "./theme/aqiThemes";
import type {
  AQIData,
  ChatMessage,
  DailyPlanResponse,
  HouseholdProfile,
  Language,
  VayuStep,
  WeeklyPlanResponse,
} from "./types/api";
import { LocationPicker } from "./components/LocationPicker";
import { OnboardingForm } from "./components/OnboardingForm";
import { DailyPlanView } from "./components/DailyPlanView";
import { SharePlanModal } from "./components/SharePlanModal";
import { ChatAssistant } from "./components/ChatAssistant";
import { PlanSkeletonView } from "./components/SkeletonCards";

const WeeklyPlanView = lazy(() =>
  import("./components/WeeklyPlanView").then((m) => ({ default: m.WeeklyPlanView }))
);
const VisionCheck = lazy(() =>
  import("./components/VisionCheck").then((m) => ({ default: m.VisionCheck }))
);

type Step = 1 | 2 | 3;
type PlanTab = "today" | "weekly" | "vision";

export function App() {
  const [step, setStep] = useState<Step>(1);
  const [tab, setTab] = useState<PlanTab>("today");
  const [location, setLocation] = useState<string>(() => loadLocation());
  const [profile, setProfile] = useState<HouseholdProfile>(() => loadProfile());
  const [aqi, setAqi] = useState<AQIData | null>(() => {
    const savedLoc = loadLocation();
    const savedAqi = loadLastAQI();
    const savedQuery = loadLastAQIQuery();
    return savedAqi && doesAqiMatchQuery(savedAqi, savedLoc, savedQuery) ? savedAqi : null;
  });
  const [lastCheckedOther, setLastCheckedOther] = useState<AQIData | null>(() => {
    const savedLoc = loadLocation();
    const savedAqi = loadLastAQI();
    const savedQuery = loadLastAQIQuery();
    return savedAqi && !doesAqiMatchQuery(savedAqi, savedLoc, savedQuery) ? savedAqi : null;
  });
  const [lastCheckedOtherQuery, setLastCheckedOtherQuery] = useState<string | null>(() => {
    const savedLoc = loadLocation();
    const savedAqi = loadLastAQI();
    const savedQuery = loadLastAQIQuery();
    return savedAqi && !doesAqiMatchQuery(savedAqi, savedLoc, savedQuery)
      ? savedQuery || savedAqi.location_name
      : null;
  });
  const [plan, setPlan] = useState<DailyPlanResponse | null>(() => {
    const savedLoc = loadLocation();
    const savedPlan = loadLastPlan();
    return savedPlan && doesAqiMatchQuery(savedPlan.aqi_data, savedLoc) ? savedPlan : null;
  });
  const [weekly, setWeekly] = useState<WeeklyPlanResponse | null>(null);
  const [loadingAqi, setLoadingAqi] = useState<boolean>(false);
  const [loadingPlan, setLoadingPlan] = useState<boolean>(false);
  const [loadingWeekly, setLoadingWeekly] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState<boolean>(!navigator.onLine);
  const [shareOpen, setShareOpen] = useState<boolean>(false);
  const [vayuOpen, setVayuOpen] = useState<boolean>(false);
  const [vayuMessages, setVayuMessages] = useState<ChatMessage[]>([]);
  const prevLanguageRef = useRef<Language>(profile.language);
  const prevScopedLocationRef = useRef<string>(location.trim().toLowerCase());

  const t = getTranslations(profile.language);
  const hasValidAqi = Boolean(aqi && doesAqiMatchQuery(aqi, location));
  const vayuStep: VayuStep = shareOpen
    ? "share"
    : step === 1
      ? "location"
      : step === 2
        ? "profile"
        : tab === "weekly"
          ? "weekly"
          : tab === "vision"
            ? "vision"
            : "plan";

  // Neutral grey-blue theme when no valid reading exists; AQI band colours only when valid for location.
  useLayoutEffect(() => {
    const activeBand = hasValidAqi && aqi ? aqi.band : "neutral";
    applyAqiTheme(activeBand);
    document.documentElement.lang = profile.language;
  }, [hasValidAqi, aqi, profile.language]);

  useEffect(() => {
    const onOnline = () => setOffline(false);
    const onOffline = () => setOffline(true);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  useEffect(() => {
    saveProfile(profile);
  }, [profile]);

  // Clear Vayu history when switching to a different city so old city context never leaks.
  useEffect(() => {
    const normalized = location.trim().toLowerCase();
    if (normalized && prevScopedLocationRef.current !== normalized) {
      prevScopedLocationRef.current = normalized;
      setVayuMessages([]);
    }
  }, [location]);

  // Single source of truth for language: stop ongoing speech & refresh active plan if changed.
  useEffect(() => {
    if (prevLanguageRef.current !== profile.language) {
      prevLanguageRef.current = profile.language;
      stopAllSpeech();
      if (step === 3 && plan && navigator.onLine) {
        void generateDailyPlan({ location, profile })
          .then((nextPlan) => {
            setPlan(nextPlan);
            saveLastPlan(nextPlan);
          })
          .catch(() => undefined);
      }
    }
  }, [profile, location, plan, step]);

  useEffect(() => {
    if (!aqi) {
      void handleFetchLocation(location, false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const resolveWithLocalFallback = (fetched: AQIData, targetLocation: string): AQIData => {
    if (fetched.source === "waqi" || fetched.source === "openaq") {
      saveLastSuccessfulAQI(fetched, targetLocation);
      return fetched;
    }
    // Only prefer saved live reading if it strictly matches the requested location.
    if (fetched.source === "demo") {
      const matchedLive = loadMatchingSavedLiveAQI(targetLocation);
      if (matchedLive) {
        return matchedLive;
      }
    }
    return fetched;
  };

  const handleFetchLocation = async (loc: string, refresh = false) => {
    const targetLocation = loc.trim();
    if (!targetLocation) {
      setError(t.location.invalidPin);
      return;
    }

    const previousAqi = aqi ?? loadLastAQI();
    const previousQuery =
      (aqi && doesAqiMatchQuery(aqi, location) ? location : loadLastAQIQuery()) ??
      previousAqi?.location_name ??
      null;
    if (!validatePinInput(targetLocation)) {
      if (previousAqi && !doesAqiMatchQuery(previousAqi, targetLocation)) {
        setLastCheckedOther(previousAqi);
        setLastCheckedOtherQuery(previousQuery);
      }
      setAqi(null);
      setPlan(null);
      setWeekly(null);
      clearLastPlan();
      setError(t.location.invalidPin);
      return;
    }

    setLoadingAqi(true);
    setError(null);
    if (previousAqi && !doesAqiMatchQuery(previousAqi, targetLocation)) {
      setLastCheckedOther(previousAqi);
      setLastCheckedOtherQuery(previousQuery);
      setAqi(null);
    }
    if (plan && !doesAqiMatchQuery(plan.aqi_data, targetLocation)) {
      setPlan(null);
      setWeekly(null);
      clearLastPlan();
    }

    try {
      const raw = await fetchAQI({ query: targetLocation, refresh });
      const resolved = resolveWithLocalFallback(raw, targetLocation);
      setAqi(resolved);
      setLastCheckedOther(null);
      setLastCheckedOtherQuery(null);
      saveLocation(targetLocation);
      saveLastAQI(resolved, targetLocation);
    } catch (err) {
      const localFallback = loadMatchingFallbackAQI(targetLocation);
      const errMsg = localizeApiError(err, t);
      if (localFallback) {
        setAqi(localFallback);
        setLastCheckedOther(null);
        setLastCheckedOtherQuery(null);
        setError(`${t.location.failedForPrefix} ${targetLocation}: ${errMsg}`);
      } else {
        if (previousAqi && !doesAqiMatchQuery(previousAqi, targetLocation)) {
          setLastCheckedOther(previousAqi);
          setLastCheckedOtherQuery(previousQuery);
        }
        setAqi(null);
        setError(`${t.location.failedForPrefix} ${targetLocation}: ${errMsg}`);
      }
    } finally {
      setLoadingAqi(false);
    }
  };

  const handleUseOtherLocation = () => {
    if (!lastCheckedOther) return;
    const restoredLocation = lastCheckedOtherQuery || lastCheckedOther.location_name;
    setLocation(restoredLocation);
    setAqi(lastCheckedOther);
    setLastCheckedOther(null);
    setLastCheckedOtherQuery(null);
    setError(null);
    saveLocation(restoredLocation);
    saveLastAQI(lastCheckedOther, restoredLocation);
  };

  const handleUseGps = () => {
    if (!("geolocation" in navigator)) {
      setError(t.location.gpsUnavailable);
      return;
    }
    setLoadingAqi(true);
    setError(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const gridLat = Number(pos.coords.latitude.toFixed(2));
          const gridLon = Number(pos.coords.longitude.toFixed(2));
          const raw = await fetchAQI({ lat: gridLat, lon: gridLon });
          const resolved = resolveWithLocalFallback(raw, raw.location_name);
          setAqi(resolved);
          setLastCheckedOther(null);
          setLocation(resolved.location_name);
          saveLocation(resolved.location_name);
          saveLastAQI(resolved, resolved.location_name);
        } catch (err) {
          setError(localizeApiError(err, t));
        } finally {
          setLoadingAqi(false);
        }
      },
      () => {
        setLoadingAqi(false);
        setError(t.location.gpsDenied);
      },
      { timeout: 8000 }
    );
  };

  const handleGeneratePlan = async () => {
    const targetLocation = location.trim();
    if (!validatePinInput(targetLocation)) {
      setError(t.location.invalidPin);
      setStep(1);
      return;
    }
    setLoadingPlan(true);
    setError(null);
    try {
      const nextPlan = await generateDailyPlan({
        location: targetLocation,
        profile,
      });
      const resolvedAqi = resolveWithLocalFallback(nextPlan.aqi_data, targetLocation);
      const syncedPlan = { ...nextPlan, aqi_data: resolvedAqi };
      setPlan(syncedPlan);
      setAqi(resolvedAqi);
      setLastCheckedOther(null);
      saveLastPlan(syncedPlan);
      saveLastAQI(resolvedAqi, targetLocation);
      setStep(3);
      setTab("today");
    } catch (err) {
      setError(localizeApiError(err, t));
    } finally {
      setLoadingPlan(false);
    }
  };

  const handleGenerateWeekly = async () => {
    setLoadingWeekly(true);
    setError(null);
    try {
      const res = await generateWeeklyPlan({
        location,
        profile,
      });
      setWeekly(res);
    } catch (err) {
      setError(localizeApiError(err, t));
    } finally {
      setLoadingWeekly(false);
    }
  };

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
        {t.steps.progressTemplate
          .replace("{current}", String(step))
          .replace("{total}", "3")}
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

      <main id="main-content">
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

              {tab === "vision" && (
                <VisionCheck location={location} profile={profile} t={t} />
              )}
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
