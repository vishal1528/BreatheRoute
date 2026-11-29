/** Session state hook managing location AQI lookup, offline fallback, profile, and plan generation. */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { getTranslations } from "../i18n";
import { fetchAQI, generateDailyPlan, generateWeeklyPlan, localizeApiError } from "../services/api";
import { stopAllSpeech } from "../services/speech";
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
} from "../services/storage";
import { applyAqiTheme } from "../theme/aqiThemes";
import type {
  AQIData,
  ChatMessage,
  DailyPlanResponse,
  HouseholdProfile,
  Language,
  VayuStep,
  WeeklyPlanResponse,
} from "../types/api";

export type Step = 1 | 2 | 3;
export type PlanTab = "today" | "weekly" | "vision";

function loadInitialAqiState(): {
  aqi: AQIData | null;
  other: AQIData | null;
  otherQuery: string | null;
} {
  const savedLoc = loadLocation();
  const savedAqi = loadLastAQI();
  const savedQuery = loadLastAQIQuery();
  if (!savedAqi) {
    return { aqi: null, other: null, otherQuery: null };
  }
  if (doesAqiMatchQuery(savedAqi, savedLoc, savedQuery)) {
    return { aqi: savedAqi, other: null, otherQuery: null };
  }
  return {
    aqi: null,
    other: savedAqi,
    otherQuery: savedQuery || savedAqi.location_name,
  };
}

function resolveWithLocalFallback(fetched: AQIData, targetLocation: string): AQIData {
  if (fetched.source === "waqi" || fetched.source === "openaq") {
    saveLastSuccessfulAQI(fetched, targetLocation);
    return fetched;
  }
  if (fetched.source === "demo") {
    const matchedLive = loadMatchingSavedLiveAQI(targetLocation);
    if (matchedLive) return matchedLive;
  }
  return fetched;
}

/** Manage AQI lookup, offline fallbacks, household profile persistence, and plan workflow state. */
export function useCleanAirSession() {
  const [step, setStep] = useState<Step>(1);
  const [tab, setTab] = useState<PlanTab>("today");
  const [location, setLocation] = useState<string>(() => loadLocation());
  const [profile, setProfile] = useState<HouseholdProfile>(() => loadProfile());
  const [initialAqi] = useState(loadInitialAqiState);
  const [aqi, setAqi] = useState<AQIData | null>(initialAqi.aqi);
  const [lastCheckedOther, setLastCheckedOther] = useState<AQIData | null>(initialAqi.other);
  const [lastCheckedOtherQuery, setLastCheckedOtherQuery] = useState<string | null>(
    initialAqi.otherQuery
  );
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
  const didInitialFetchRef = useRef<boolean>(false);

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

  useLayoutEffect(() => {
    applyAqiTheme(hasValidAqi && aqi ? aqi.band : "neutral");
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

  useEffect(() => {
    const normalized = location.trim().toLowerCase();
    if (normalized && prevScopedLocationRef.current !== normalized) {
      prevScopedLocationRef.current = normalized;
      setVayuMessages([]);
    }
  }, [location]);

  useEffect(() => {
    if (prevLanguageRef.current === profile.language) return;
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
  }, [profile, location, plan, step]);

  const handleFetchLocation = useCallback(
    async (loc: string, refresh = false) => {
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
        } else {
          if (previousAqi && !doesAqiMatchQuery(previousAqi, targetLocation)) {
            setLastCheckedOther(previousAqi);
            setLastCheckedOtherQuery(previousQuery);
          }
          setAqi(null);
        }
        setError(`${t.location.failedForPrefix} ${targetLocation}: ${errMsg}`);
      } finally {
        setLoadingAqi(false);
      }
    },
    [aqi, location, plan, t]
  );

  useEffect(() => {
    if (didInitialFetchRef.current) return;
    didInitialFetchRef.current = true;
    if (!aqi) {
      void Promise.resolve().then(() => handleFetchLocation(location, false));
    }
  }, [aqi, handleFetchLocation, location]);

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
      const nextPlan = await generateDailyPlan({ location: targetLocation, profile });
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
      const res = await generateWeeklyPlan({ location, profile });
      setWeekly(res);
    } catch (err) {
      setError(localizeApiError(err, t));
    } finally {
      setLoadingWeekly(false);
    }
  };

  return {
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
  };
}
