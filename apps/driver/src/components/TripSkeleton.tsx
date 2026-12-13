"use client";

export function TripSkeleton() {
  return (
    <div className="mx-auto w-full max-w-lg space-y-4 px-4 py-4" aria-busy="true" aria-label="Loading assigned trip">
      <div className="flex items-center justify-between rounded-card border border-border bg-surface p-4 shadow-card">
        <div className="space-y-2">
          <div className="h-4 w-24 animate-pulse rounded bg-surface-subtle" />
          <div className="h-6 w-44 animate-pulse rounded bg-surface-subtle" />
        </div>
        <div className="h-9 w-20 animate-pulse rounded-xl bg-surface-subtle" />
      </div>

      <div className="rounded-card border border-border bg-surface p-4 shadow-card space-y-4">
        <div className="flex items-baseline justify-between">
          <div className="h-4 w-28 animate-pulse rounded bg-surface-subtle" />
          <div className="h-8 w-24 animate-pulse rounded bg-surface-subtle" />
        </div>
        <div className="h-3 w-full animate-pulse rounded-full bg-surface-subtle" />
        <div className="grid grid-cols-2 gap-3 pt-2">
          <div className="h-24 animate-pulse rounded-xl bg-surface-subtle" />
          <div className="h-24 animate-pulse rounded-xl bg-surface-subtle" />
        </div>
      </div>

      <div className="rounded-card border border-border bg-surface p-4 shadow-card space-y-3">
        <div className="h-4 w-32 animate-pulse rounded bg-surface-subtle" />
        <div className="h-20 animate-pulse rounded-xl bg-surface-subtle" />
        <div className="h-14 animate-pulse rounded-xl bg-surface-subtle" />
        <div className="h-14 animate-pulse rounded-xl bg-surface-subtle" />
      </div>
    </div>
  );
}

