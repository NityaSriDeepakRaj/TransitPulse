# TransitPulse User App (`apps/user`)

Mobile-first commuter app built with Next.js (App Router), TypeScript, Tailwind CSS, and Framer Motion, following the muted design tokens in `CONTEXT.md` (Section 12) and the API/WebSocket contracts in `contracts/openapi.yaml` and `contracts/events.md`.

## Features

- **One-tap guest start** (`POST /api/v1/auth/guest`) or anonymous Passenger ID sign-in (`POST /api/v1/auth/login`)
- **Stop picker** with live search and transient **"Use my location"** snapping (`GET /api/v1/stops?lat=...&lon=...` — coordinates are never persisted)
- **Priority class selector** (`general`, `student`, `senior`, `disabled`) with fairness aging explanation
- **Live queue screen** with real-time WebSocket (`/ws/user`) + polling fallback:
  - Queue position (`queue_rank`) and aged priority score
  - Live wait timer (`mm:ss`)
  - Next-bus ETA and predicted load
  - Stop crowd level (colour + icon + word: `Calm` / `Rising` / `Crowded` / `Overcrowded`)
  - Two-step **Leave queue** confirmation (`DELETE /api/v1/queue-requests/{request_id}`)
- **Mock-data mode** (`NEXT_PUBLIC_MOCK=1`) so the full commuter flow runs standalone without the backend.

## Setup & Run (PowerShell)

```powershell
cd apps\user
copy .env.example .env.local
npm install
```

### Run against live backend (default `http://localhost:8000`)

```powershell
cd apps\user
npm run dev
```

For phones on the same Wi-Fi LAN, set `NEXT_PUBLIC_API_URL=http://<YOUR_LAN_IP>:8000` in `apps/user/.env.local` (or open `http://<YOUR_LAN_IP>:3000` directly).

### Run in standalone mock-data mode (no backend required)

```powershell
cd apps\user
$env:NEXT_PUBLIC_MOCK="1"; npm run dev
```
