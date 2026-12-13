# TransitPulse Admin Dashboard (`apps/admin`)

Next.js (App Router) + TypeScript + Tailwind CSS operations dashboard for BMTC fleet rebalancing, crowd pressure monitoring, ticket-vs-sensor reconciliation, and simulator demo controls. Runs on **port 3002**.

## Setup

```powershell
cd apps\admin
npm install
```

## Run in Mock Mode (no backend required)

```powershell
cd apps\admin
$env:NEXT_PUBLIC_MOCK="1"
npm run dev
```

Open `http://localhost:3002` and sign in with demo credentials `admin` / `admin123`.

## Run with Live Backend & WebSocket (LAN-ready)

1. Start the simulator (port `8100`) and FastAPI backend (port `8000`) on `0.0.0.0`.
2. Set `NEXT_PUBLIC_API_URL` (defaults to `http://localhost:8000`; set to your machine's LAN IP such as `http://192.168.1.42:8000` for phones/tablets on the same Wi-Fi):

```powershell
cd apps\admin
$env:NEXT_PUBLIC_MOCK="0"
$env:NEXT_PUBLIC_API_URL="http://localhost:8000"
npm run dev
```

## Production Build

```powershell
cd apps\admin
npm run build
npm run start
```
