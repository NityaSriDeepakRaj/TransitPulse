# TransitPulse: 7-minute pitch (4 speakers)

**Tone:** calm, human, confident. Start with a story, end with the same story resolved.
**Fill-ins:** anything in `[square brackets]` must be replaced with real numbers from Phase 6 before the pitch. Do not invent them. If a number is not ready, cut the sentence.

## 1. Run sheet

| Time | Speaker | Segment | Slide |
|---|---|---|---|
| 0:00–1:45 | **S1** | Story + the real problem | 1, 2 |
| 1:45–3:30 | **S2** | What TransitPulse is and how it works | 3, 4, 5 |
| 3:30–5:15 | **S3** | Live demo | 6 |
| 5:15–7:00 | **S4** | Results, what is new, honesty, close | 7, 8 |

Speaking pace is about 130 words per minute. Each script below is about 230 to 250 words, so it fits its slot with the pauses and clicks.

Roles: S1 = storyteller, S2 = the technical lead, S3 = demo driver (admin laptop), S4 = evidence and close. During the demo S2 silently holds the two phones (user and driver).

---

## 2. Scripts

### S1: Story and problem (0:00–1:45)

*[Start before any slide shows. Slow and quiet. Click to Slide 1 on "Lakshmi".]*

It is twenty to seven on a Saturday evening in Basavanagudi. The groundnut fair is on, the streets are full, and Lakshmi, who is sixty-eight, has been standing at a bus stop for twenty-five minutes with her shopping.

A bus arrives. It is full. The doors open, no one can get on. It leaves. Ten minutes later, a second bus. Also full. Lakshmi is not angry. She has done this before. She just waits.

Now picture the same city, the same hour. A few kilometres away, on another route, a fifty-seat bus rolls past a stop with eleven people on board.

Nobody made a mistake. The schedule did exactly what it was designed to do.

*[Pause. Click to Slide 2.]*

That is the real problem. Our buses run on timetables written months ago, and crowds do not read timetables. Fairs, rain, office closing time: the crowd shows up, and the fleet cannot respond, because nobody can see the crowd, and nobody has a fair way to decide who should be served first.

Part of the problem is not how many buses there are. It is where they are at the moment people need them. BMTC holds 6,981 vehicles across 50 depots (`data/reference/fleet_performance.csv`, 2025–26, with 6,281 schedules operated).

Lakshmi is a composite. But her wait is a number we can measure, and we measured it.

We are TransitPulse. **[Name of S2]** will show you what we built.

---

### S2: What it is and how it works (1:45–3:30)

*[Slides 3, 4, 5]*

Thank you. TransitPulse keeps every route exactly as it is. We never cancel a route and we never invent one. What changes is how many buses serve each route at each moment.

Three signals tell us what is happening. Passengers join a queue in our app with one tap. Every ticket and every pass tap records where someone boarded and where they are going. And sensors on the doors count people in and out.

All of it flows in real time into one database, and from there into three things.

First, a **Crowd Pressure Index** for every stop: how many people are waiting, for how long, how fast the crowd is growing, how much seat capacity is coming, and how many were left behind.

Second, a **forecast** for the next five, ten, fifteen and thirty minutes, so buses move before the crowd peaks.

Third, an **allocation engine** that recommends which buses should go where.

Three things make it different. **Fairness:** every passenger has a priority, so a senior citizen counts for more, but waiting time keeps adding up, so nobody is ignored forever. **Explainability:** every recommendation shows why, with the expected time saved and the cost to the route the bus is taken from. And **a human decides:** the admin accepts or declines, and only then does the driver's phone change.

One more safeguard: when door sensors and tickets disagree, we flag it. A missing ticket, a slow conductor, a rider going past their stop.

And privacy: anonymous IDs and a priority class. No faces. No names.

*[Hand over]* **[Name of S3]** will show it running.

---

### S3: Live demo (3:30–5:15)

*[Slide 6 stays up as a title; switch to the admin laptop. Narrate as you click. About 100 seconds of action, so keep sentences short.]*

| Beat | Action | What to say |
|---|---|---|
| 1 (15 s) | Admin dashboard, normal evening, calm muted network graph | "This is Bengaluru's bus network, 24 routes and 646 stops. Right now it is calm. Node size is how many people are waiting; colour is how crowded." |
| 2 (20 s) | Start the **Basavanagudi fair** scenario in the simulator; nodes near Bull Temple grow and pulse | "Now the fair begins. Watch Basavanagudi. The nodes grow, the pressure index climbs, and the growing ones pulse." |
| 3 (25 s) | A recommendation card appears: move 3 buses from the low-pressure route to the Basavanagudi corridor. Open **Why this?** | "TransitPulse recommends moving buses off a quiet route. And here is why: these stops, this waiting time, this priority mix, an expected ~5 minutes saved, and this is what it costs the route we take them from." |
| 4 (15 s) | Click **Accept**. Driver phone (held by S2) updates with the new route | "The officer accepts. The driver's phone now shows the new route. Nothing else, just where to go." |
| 5 (15 s) | User phone (held by S2): pick Basavanagudi stop, join queue, timer starts, senior priority | "And this is Lakshmi's side: one tap, her timer starts, and as a senior citizen her priority is higher, but every minute she waits counts for her more." |
| 6 (10 s) | Anomaly alert: sensor count above ticket count on one bus | "And here, sensors say forty-one people are on board, tickets say thirty-three. The system flags it before revenue is lost." |

**Fallback:** if anything fails, play the 90-second screen recording (`docs/demo_fallback.mp4`) and narrate over it. Record it before the pitch.

*[Hand over]* **[Name of S4]** will tell you if it works.

---

### S4: Results, what is new, close (5:15–7:00)

*[Slides 7, 8]*

Does it work? Across **5 random seeds (`160` full-day simulator runs)** comparing our LightGBM-powered `TransitPulse` (with a simulated 60-second admin approval delay) against today's rigid fixed schedule on identical demand and fleet, on the **Basavanagudi fair (`1.0×`, `n = 5`)** TransitPulse delivered **20.8% lower average effective wait** (`566.9 → 449.0 s`), **18.3% lower p95 tail wait** (`2541.4 → 2077.3 s`), **29.4% lower wait in the fair zone**, and **57.4% fewer unserved passengers** (`6.92% → 2.95%`). Even when we cap human throughput at **6 grouped approvals per hour** (`TransitPulse-limited`, `n = 5`), operators still capture **12.0% lower average wait and 35.4% fewer unserved riders**. On our strongest unseen stress test, the **held-out Majestic rain surge (`n = 5`)**, TransitPulse held at **18.5% lower average wait, 35.3% lower focus-zone wait, and 58.9% fewer unserved riders** (and `-20.9%` wait / `-66.5%` unserved on held-out route failure `252-F`). To be completely candid: an instant, zero-delay greedy dispatcher moves buses faster on raw wait time (`409.5 s` vs `449.0 s`), but requires ~920+ ungrouped approvals per day; our contribution is human-approved, explainable rebalancing that preserves operator oversight.

Now, being honest. Our passenger demand is synthetic, calibrated to real Bengaluru stops, routes and ward populations. We are not claiming real-world numbers. We are claiming the method works, and the design accepts real feeds the day we get them.

Nothing here is individually new. Live tracking, demand forecasting and dynamic dispatch all exist. What is new is putting them together under rules a government can trust: **fixed routes, fairness by design, explanations for every decision, human approval, and a live check between tickets and sensors.**

Next: a pilot on one real corridor with BMTC data, real sensor integration, and a network that keeps working when communications fail.

Back to Lakshmi. With TransitPulse, at six-fifteen the system sees the fair building and recommends two extra buses. An officer taps accept. At twenty to seven her bus has room, and a seat for the senior citizen who has been waiting.

We are building a bus system that notices. Thank you.

---

## 3. Slide plan (8 slides, minimal text)

| # | Content | Visual |
|---|---|---|
| 1 | "Lakshmi, 68, 6:40 pm, Basavanagudi" | One calm illustration or photo-free graphic: a stop with a queue and a full bus |
| 2 | "The schedule can't see the crowd" | Split: crowded stop vs an almost empty bus |
| 3 | "TransitPulse: fixed routes, flexible fleet" | One-line definition + 3 signal icons (app, tickets/taps, door sensors) |
| 4 | Architecture | Simple flow: signals → database → pressure index, forecast, allocation → admin → driver |
| 5 | Fairness, explainability, human decides | Three short statements with one example score breakdown |
| 6 | "Live demo" | Title only |
| 7 | Results | Baseline vs TransitPulse bars (avg wait, max wait, left-behind), unseen scenarios |
| 8 | "A bus system that notices" | Pilot next steps, team names |

Use the app's muted palette (off-white, one teal accent, sage/amber/brick for severity). No neon, no animations that distract.

---

## 4. Likely judge questions and honest answers

| Question | Answer |
|---|---|
| Is the data real? | The network, stops and ward populations are real Bengaluru data. Passenger arrivals, tickets and sensor counts are simulated from calibrated parameters, because that data isn't public. We say so, and test on scenarios the models never saw. |
| Isn't this just adding more buses? | No. The fleet size stays the same. We move buses between existing routes based on demand, and we show the cost to the route we take a bus from. |
| What is actually new? | The combination: fairness-aware dispatch with priority and aging, human-approved rebalancing on fixed routes, explanations, and a live ticket-vs-sensor reconciliation. We don't claim to be the first to track or forecast crowds. |
| Why a human approver? | Government deployment needs accountability. The system recommends; officers decide. It also makes errors visible. |
| Is it fair, or does it just favour big crowds? | Priority classes plus aging mean a small stop with a long-waiting senior still gets served. We report max wait and the spread of waiting times, not only averages. |
| What about privacy? | Anonymous IDs and a priority class only; live location is converted to the nearest stop and not stored; no facial recognition. |
| What if sensors fail? | We treat tickets and sensors as cross-checks, flag disagreements, and fall back to ticket data. A distractor test (sensor faults) is in our simulation. |
| How would it scale to all of BMTC? | The model works per corridor, so it scales by adding corridors. The pilot has 24 routes and 646 stops. |
| Cost and effort to deploy? | Door sensors and ticketing machines are largely already in use at BMTC [verify]; the new part is software. |
| How do you know the improvement isn't from your own simulator? | The baseline runs on the same simulated demand and seeds, and we test on held-out scenarios with a demand-scale sensitivity check (0.5×, 1×, 1.5×). |

---

## 5. Rehearsal checklist

- [ ] Full run with a timer, target 6:45 (leave 15 seconds spare)
- [ ] Hand-offs rehearsed: last line of each speaker, first line of the next
- [ ] Demo runs from a fresh start in under 100 seconds; fallback video recorded
- [ ] Phones charged, on the same network as the backend; database woken up (first query is slow)
- [ ] Backup: the pitch deck as a PDF, results table printed
- [ ] Every `[bracket]` filled with a real number, or its sentence removed
- [ ] Each speaker can answer the questions in section 4

## 6. Claims to avoid

- "First-ever" or "no one has done this."
- Any improvement number that wasn't produced by the evaluation runner.
- Presenting simulated results as real-world results.
- Quoting BMTC figures that aren't in our data or can't be sourced.

## 7. Fill-in checklist (update after Phase 6)

- [x] **20.8%** average effective wait reduction vs fixed schedule (`basavanagudi_fair@1.0`, `n = 5` seeds `42–46`, `lightgbm_cpi`; `21.2%` on `normal_weekday`, `21.3%` on `route_failure_401k`)
- [x] **18.3%** p95 tail wait reduction on `basavanagudi_fair@1.0` (`n = 5`; `29.4%` focus-zone wait reduction; `16.4%` p95 / `35.3%` focus-zone wait reduction on held-out `test_majestic_rain_surge`; `0.0%` absolute max wait reduction because abandoned riders hit the `2700 s ± 600 s` patience ceiling)
- [x] **57.4%** fewer unserved passengers on `basavanagudi_fair@1.0` (`n = 5`; `58.9%` on `test_majestic_rain_surge`, `66.5%` on `test_route_failure_252f`, `68.5%` on `test_itpl_surge`)
- [x] Held-out scenarios (`n = 5` each, `lightgbm_cpi`): `test_majestic_rain_surge` (`-18.5%` eff. wait, `-35.3%` focus wait, `-58.9%` unserved), `test_route_failure_252f` (`-20.9%` eff. wait, `-23.2%` focus wait, `-66.5%` unserved), `test_itpl_surge` (`-20.4%` eff. wait, `-5.5%` focus wait — weak surge, `-68.5%` unserved)
- [x] Number of seeds & runs: `n = 5` seeds (`42–46`) × `8` scenario/scales × `4` policies = `160` full-day runs (`docs/evaluation_results.csv`, `0` conservation errors); explicitly discloses that zero-delay `Greedy` beats `TransitPulse` on raw wait times at ~920+ ungrouped approvals/day
- [x] Fleet size figure and its source: `6,981` vehicles held / `6,281` schedules operated across `50` depots (`data/reference/fleet_performance.csv`, 2025–26)
- [x] Minutes saved in the demo's recommendation card: `~5 min` (`310 s` on Basavanagudi grouped dispatch)
- [ ] Speaker names