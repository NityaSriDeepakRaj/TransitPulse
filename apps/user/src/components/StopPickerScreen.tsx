"use client";

import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ArrowRight, LocateFixed, LogOut, MapPin, Search, X } from "lucide-react";
import { listStops } from "@/lib/apiClient";
import type { StopWithCrowd } from "@/lib/contracts";
import { CrowdBadge } from "./CrowdBadge";

interface StopPickerScreenProps {
  token: string;
  displayName: string;
  mockMode: boolean;
  selectedStop: StopWithCrowd | null;
  onSelectStop: (stop: StopWithCrowd) => void;
  onContinue: () => void;
  onSignOut: () => void;
}

export function StopPickerScreen({
  token,
  displayName,
  mockMode,
  selectedStop,
  onSelectStop,
  onContinue,
  onSignOut,
}: StopPickerScreenProps) {
  const [search, setSearch] = useState("");
  const [stops, setStops] = useState<StopWithCrowd[]>([]);
  const [loading, setLoading] = useState(true);
  const [locating, setLocating] = useState(false);
  const [locationActive, setLocationActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [locationNote, setLocationNote] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (locationActive && !search.trim()) {
      return;
    }

    const timer = setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const items = await listStops({
          token,
          search: search.trim() || undefined,
          mockMode,
        });
        if (!active) return;
        setStops(items.slice(0, 40));
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Could not load bus stops right now.");
      } finally {
        if (active) setLoading(false);
      }
    }, 180);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [token, search, mockMode, locationActive]);

  const snapCoordinates = async (lat: number, lon: number, label: string) => {
    setLocating(true);
    setError(null);
    try {
      const items = await listStops({
        token,
        lat,
        lon,
        radius_m: 3000,
        mockMode,
      });
      setLocationActive(true);
      setSearch("");
      setStops(items.slice(0, 20));
      if (items.length > 0) {
        onSelectStop(items[0]);
        setLocationNote(`${label}: ${items[0].stop_name}. Coordinates were not saved.`);
      } else {
        setLocationNote("No stops found within 3 km. Please search by stop name below.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to look up nearby stops.");
    } finally {
      setLocating(false);
    }
  };

  const handleUseLocation = () => {
    setError(null);
    setLocationNote(null);

    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setLocationNote("Location is unavailable in this browser. Search by stop name below.");
      return;
    }

    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        void snapCoordinates(pos.coords.latitude, pos.coords.longitude, "Nearest stop matched");
      },
      () => {
        setLocating(false);
        setLocationNote(
          "Location permission was declined or unavailable. Search for your stop below.",
        );
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 60000 },
    );
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
      className="flex flex-1 flex-col"
    >
      <header className="sticky top-0 z-10 border-b border-border bg-bg/95 px-4 pb-3 pt-4 backdrop-blur-sm">
        <div className="flex items-center justify-between gap-2">
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-muted">
              Step 1 of 2 · {mockMode ? "Demo data" : "Live stops"}
            </p>
            <h1 className="text-xl font-semibold text-text">Choose your bus stop</h1>
          </div>
          <button
            type="button"
            onClick={onSignOut}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-control border border-border bg-surface px-3 text-xs font-medium text-muted transition-colors hover:text-text"
            aria-label={`Signed in as ${displayName}. Sign out`}
          >
            <span className="max-w-[96px] truncate">{displayName}</span>
            <LogOut size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="mt-3 space-y-2.5">
          <div className="relative">
            <Search
              size={18}
              className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setLocationActive(false);
                setLocationNote(null);
                setSearch(e.target.value);
              }}
              placeholder="Search stop name, e.g. Majestic, Silk Board"
              aria-label="Search bus stops"
              className="min-h-[48px] w-full rounded-control border border-border bg-surface pl-10 pr-10 text-sm text-text placeholder:text-muted shadow-soft"
            />
            {search ? (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setLocationActive(false);
                }}
                aria-label="Clear search"
                className="absolute right-2 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-control text-muted hover:text-text"
              >
                <X size={16} />
              </button>
            ) : null}
          </div>

          <button
            type="button"
            onClick={handleUseLocation}
            disabled={locating}
            className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-control border border-border bg-surface px-4 text-sm font-medium text-accent shadow-soft transition-colors hover:bg-accent-soft disabled:opacity-60"
          >
            <LocateFixed size={18} strokeWidth={2} aria-hidden="true" />
            <span>{locating ? "Finding nearest stop..." : "Use my location"}</span>
          </button>

          {locationNote ? (
            <p className="rounded-control border border-border bg-surface px-3 py-2 text-xs text-muted">
              {locationNote}
            </p>
          ) : null}
        </div>
      </header>

      <div className="flex-1 space-y-2.5 px-4 py-4 pb-28">
        {error ? (
          <div
            role="alert"
            className="rounded-card border border-[#E4BEB9] bg-[#FAEEED] p-4 text-sm text-[#852D27]"
          >
            <p className="font-medium">Could not load stops</p>
            <p className="mt-1 text-xs">{error}</p>
          </div>
        ) : null}

        {loading ? (
          <div className="space-y-2.5" aria-label="Loading bus stops">
            {[0, 1, 2, 3, 4].map((idx) => (
              <div
                key={idx}
                className="h-20 animate-pulse rounded-card border border-border bg-surface p-4"
              >
                <div className="h-4 w-2/3 rounded bg-border" />
                <div className="mt-3 h-3 w-1/3 rounded bg-border" />
              </div>
            ))}
          </div>
        ) : stops.length === 0 ? (
          <div className="rounded-card border border-border bg-surface p-6 text-center shadow-soft">
            <p className="text-sm font-medium text-text">No matching stops found</p>
            <p className="mt-1 text-xs text-muted">
              Try a shorter name like Majestic, Jayanagara, or KR Market.
            </p>
          </div>
        ) : (
          <ul className="space-y-2.5" role="listbox" aria-label="Bus stops">
            {stops.map((stop) => {
              const isSelected = selectedStop?.stop_id === stop.stop_id;
              const waiting = stop.latest_crowd?.waiting ?? 0;
              const cpi = stop.latest_crowd?.cpi ?? 0;
              const routesCount = stop.n_routes ? Math.round(stop.n_routes) : null;

              return (
                <li key={stop.stop_id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => onSelectStop(stop)}
                    className={`flex min-h-[72px] w-full items-center justify-between gap-3 rounded-card border p-4 text-left transition-colors ${
                      isSelected
                        ? "border-accent bg-accent-soft shadow-soft"
                        : "border-border bg-surface shadow-soft hover:border-[#C5CDD6]"
                    }`}
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex items-start gap-2">
                        <MapPin
                          size={16}
                          className={`mt-0.5 shrink-0 ${
                            isSelected ? "text-accent" : "text-muted"
                          }`}
                          aria-hidden="true"
                        />
                        <span className="text-sm font-semibold leading-snug text-text">
                          {stop.stop_name}
                        </span>
                      </div>
                      <p className="pl-6 text-xs text-muted">
                        {stop.ward || "Bengaluru"}
                        {routesCount ? ` · ${routesCount} route${routesCount > 1 ? "s" : ""}` : ""}
                        {` · ${waiting} waiting`}
                      </p>
                    </div>
                    <div className="shrink-0">
                      <CrowdBadge cpi={cpi} size="sm" />
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="sticky bottom-0 border-t border-border bg-bg/95 px-4 py-3 backdrop-blur-sm">
        <button
          type="button"
          disabled={!selectedStop}
          onClick={onContinue}
          className="flex min-h-[54px] w-full items-center justify-center gap-2 rounded-control bg-accent px-5 text-base font-medium text-white shadow-soft transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-[#9DB0B3]"
        >
          <span>
            {selectedStop ? "Continue with this stop" : "Select a stop to continue"}
          </span>
          <ArrowRight size={18} strokeWidth={2} aria-hidden="true" />
        </button>
      </div>
    </motion.div>
  );
}
