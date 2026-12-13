# TransitPulse Driver App (`apps/driver`)

Mobile-first Next.js (App Router + TypeScript + Tailwind CSS + Framer Motion) driver console running on port **3001**.

## Features
- **Driver Login**: Authenticates against `POST /api/v1/auth/login` (`role: "driver"`), or runs standalone in mock mode (`NEXT_PUBLIC_MOCK=1`).
- **Assigned Route & Trip Only**: Displays only the driver's assigned bus, route, trip ID, and upcoming stops with live queue counts, CPI crowd bands, and priority breakdowns.
- **Boarding Count Controls**: Glanceable onboard capacity meter and large touch buttons (`+1`, `+5`, `-1`) to log boarded/alighted counts via `POST /api/v1/driver/boarding`.
- **Dispatch / Reassignment Banner**: Receives real-time `dispatch.decided` and `driver.assignment.updated` events over `/ws/driver` and provides one-tap acknowledgement via `POST /api/v1/driver/dispatches/{id}/ack`.

## Environment
Copy `.env.example` to `.env.local`:
```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_MOCK=0
```
Set `NEXT_PUBLIC_API_URL` to your backend machine's LAN IP (e.g. `http://192.168.1.42:8000`) when opening on a driver phone over Wi-Fi. Set `NEXT_PUBLIC_MOCK=1` to run without the backend.

## Run Commands
```powershell
cd apps\driver
npm install
npm run dev
```
Open `http://localhost:3001` (or `http://<LAN-IP>:3001` on a phone).
