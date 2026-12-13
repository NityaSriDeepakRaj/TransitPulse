"use client";

import { useEffect, useState } from "react";
import { AnimatePresence, MotionConfig } from "framer-motion";
import {
  getAuthMe,
  getQueueRequest,
  guestStart,
  joinQueue,
  leaveQueue,
  listStops,
  loginPassenger,
} from "@/lib/apiClient";
import { isMockEnvEnabled } from "@/lib/config";
import type { PriorityClass, QueueRequestView, StopWithCrowd } from "@/lib/contracts";
import { LiveQueueScreen } from "./LiveQueueScreen";
import { PriorityJoinScreen } from "./PriorityJoinScreen";
import { StopPickerScreen } from "./StopPickerScreen";
import { WelcomeScreen } from "./WelcomeScreen";

type ScreenStep = "welcome" | "stop" | "priority" | "live";

interface PersistedSession {
  token: string;
  subjectId: string;
  displayName: string;
  priorityClass: PriorityClass;
  mockMode: boolean;
  selectedStop?: StopWithCrowd | null;
  activeRequest?: QueueRequestView | null;
}

const STORAGE_KEY = "transitpulse_user_session_v1";

export function CommuterApp() {
  const [hydrated, setHydrated] = useState(false);
  const [step, setStep] = useState<ScreenStep>("welcome");
  const [token, setToken] = useState<string | null>(null);
  const [subjectId, setSubjectId] = useState<string>("");
  const [displayName, setDisplayName] = useState<string>("Guest Rider");
  const [priorityClass, setPriorityClass] = useState<PriorityClass>("general");
  const [mockMode, setMockMode] = useState<boolean>(() => isMockEnvEnabled());
  const [selectedStop, setSelectedStop] = useState<StopWithCrowd | null>(null);
  const [activeRequest, setActiveRequest] = useState<QueueRequestView | null>(null);

  const [authLoading, setAuthLoading] = useState(false);
  const [joinLoading, setJoinLoading] = useState(false);
  const [leaveLoading, setLeaveLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const restore = async () => {
      try {
        const raw = window.localStorage.getItem(STORAGE_KEY);
        if (!raw) {
          setHydrated(true);
          return;
        }
        const saved = JSON.parse(raw) as PersistedSession;
        const effectiveMock = isMockEnvEnabled() || Boolean(saved.mockMode);
        if (!saved.token) {
          setHydrated(true);
          return;
        }

        // Verify token with backend (unless mock mode)
        if (!effectiveMock) {
          await getAuthMe(saved.token, false);
        }

        setToken(saved.token);
        setSubjectId(saved.subjectId);
        setDisplayName(saved.displayName || "Guest Rider");
        setPriorityClass(saved.priorityClass || "general");
        setMockMode(effectiveMock);
        setSelectedStop(saved.selectedStop ?? null);

        if (saved.activeRequest && saved.selectedStop && !effectiveMock) {
          try {
            const freshReq = await getQueueRequest(saved.activeRequest.request_id, saved.token, false);
            if (freshReq.status === "waiting" || freshReq.status === "bypassed" || freshReq.status === "served") {
              setActiveRequest(freshReq);
              setStep("live");
              setHydrated(true);
              return;
            }
          } catch {
            // active request expired or cleared on backend restart; return to stop picker
          }
        }

        if (saved.selectedStop && saved.activeRequest && effectiveMock) {
          // In mock mode, re-fetch stops so stop card is populated, stay at stop picker cleanly
          const stops = await listStops({ token: saved.token, mockMode: true });
          const match = stops.find((s) => s.stop_id === saved.selectedStop?.stop_id) ?? null;
          setSelectedStop(match);
        }

        setStep("stop");
      } catch {
        window.localStorage.removeItem(STORAGE_KEY);
      } finally {
        setHydrated(true);
      }
    };

    void restore();
  }, []);

  useEffect(() => {
    if (!hydrated) return;
    if (!token) {
      window.localStorage.removeItem(STORAGE_KEY);
      return;
    }
    const payload: PersistedSession = {
      token,
      subjectId,
      displayName,
      priorityClass,
      mockMode,
      selectedStop,
      activeRequest,
    };
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
  }, [hydrated, token, subjectId, displayName, priorityClass, mockMode, selectedStop, activeRequest]);

  const handleGuestStart = async (overrideMock?: boolean) => {
    const useMock = overrideMock ?? mockMode;
    setAuthLoading(true);
    setError(null);
    try {
      const resp = await guestStart(priorityClass, useMock);
      setToken(resp.access_token);
      setSubjectId(resp.subject_id);
      setDisplayName(resp.display_name || "Guest Rider");
      setMockMode(useMock);
      setStep("stop");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not start a guest session. Check that the backend is running.",
      );
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogin = async (passengerId: string, chosenPriority: PriorityClass) => {
    setAuthLoading(true);
    setError(null);
    try {
      const resp = await loginPassenger(
        { passenger_id: passengerId, priority_class: chosenPriority },
        mockMode,
      );
      setToken(resp.access_token);
      setSubjectId(resp.subject_id);
      setDisplayName(resp.display_name || "Anonymous Passenger");
      setPriorityClass(chosenPriority);
      setStep("stop");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Sign in failed. Check that the backend is running.",
      );
    } finally {
      setAuthLoading(false);
    }
  };

  const handleJoinQueue = async () => {
    if (!token || !selectedStop) return;
    setJoinLoading(true);
    setError(null);
    try {
      const created = await joinQueue({
        token,
        body: {
          stop_id: selectedStop.stop_id,
          priority_class: priorityClass,
        },
        passenger_id: subjectId,
        mockMode,
      });
      setActiveRequest(created);
      setStep("live");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not join the queue. Try again.");
    } finally {
      setJoinLoading(false);
    }
  };

  const handleLeaveQueue = async () => {
    if (!token || !activeRequest) return;
    setLeaveLoading(true);
    setError(null);
    try {
      await leaveQueue(activeRequest.request_id, token, mockMode);
      setActiveRequest(null);
      setStep("stop");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not leave the queue. Try again.");
    } finally {
      setLeaveLoading(false);
    }
  };

  const handleSignOut = () => {
    setToken(null);
    setSubjectId("");
    setDisplayName("Guest Rider");
    setSelectedStop(null);
    setActiveRequest(null);
    setError(null);
    setStep("welcome");
  };

  if (!hydrated) {
    return (
      <div className="flex flex-1 flex-col gap-4 px-4 py-8" aria-label="Loading TransitPulse">
        <div className="h-10 w-44 animate-pulse rounded-control bg-border" />
        <div className="h-28 animate-pulse rounded-card bg-surface border border-border" />
        <div className="mt-auto h-14 animate-pulse rounded-control bg-border" />
      </div>
    );
  }

  return (
    <MotionConfig reducedMotion="user">
      <AnimatePresence mode="wait">
        {step === "welcome" ? (
          <WelcomeScreen
            key="welcome"
            loading={authLoading}
            error={error}
            mockMode={mockMode}
            onGuestStart={() => void handleGuestStart()}
            onLogin={(pid, prio) => void handleLogin(pid, prio)}
            onEnableMockMode={() => {
              setMockMode(true);
              void handleGuestStart(true);
            }}
          />
        ) : step === "stop" && token ? (
          <StopPickerScreen
            key="stop"
            token={token}
            displayName={displayName}
            mockMode={mockMode}
            selectedStop={selectedStop}
            onSelectStop={(stop) => {
              setSelectedStop(stop);
              setError(null);
            }}
            onContinue={() => {
              setError(null);
              setStep("priority");
            }}
            onSignOut={handleSignOut}
          />
        ) : step === "priority" && token && selectedStop ? (
          <PriorityJoinScreen
            key="priority"
            token={token}
            mockMode={mockMode}
            stop={selectedStop}
            priorityClass={priorityClass}
            joining={joinLoading}
            error={error}
            onChangePriority={setPriorityClass}
            onBack={() => {
              setError(null);
              setStep("stop");
            }}
            onJoinQueue={() => void handleJoinQueue()}
          />
        ) : step === "live" && token && selectedStop && activeRequest ? (
          <LiveQueueScreen
            key="live"
            token={token}
            mockMode={mockMode}
            stop={selectedStop}
            initialRequest={activeRequest}
            leaving={leaveLoading}
            error={error}
            onLeaveQueue={() => void handleLeaveQueue()}
            onStartNewTrip={() => {
              setActiveRequest(null);
              setError(null);
              setStep("stop");
            }}
          />
        ) : null}
      </AnimatePresence>
    </MotionConfig>
  );
}
