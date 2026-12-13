# TransitPulse Metric Definitions (`contracts/metrics.md`)

Canonical mathematical definitions, units, edge-case rules, and database/API field mappings for all TransitPulse metrics.
All tunable constants are defined in [`contracts/constants.yaml`](./constants.yaml) and referenced symbolically below.

---

## Conventions & Units

- **Time & Wait Durations**: Stored and returned in **seconds** (`DOUBLE PRECISION`).
- **Bus Capacity**: Default $C = \text{fleet.default\_bus\_capacity} = 50$ passengers (`buses.capacity`).
- **Active Waiting Set at stop $s$ at time $t$**:
  $$\mathcal{W}_s(t) = \{ i \in \text{queue\_requests} \mid \text{stop\_id}_i = s \land \text{status}_i \in \{\text{'waiting'}, \text{'bypassed'}\} \land \text{created\_at}_i \le t \}$$
  *(Requests marked `'bypassed'` after a full bus passed are still waiting at the stop, continue accruing wait time/aging, and are additionally counted in the unserved set $\mathcal{U}_s(t)$. Requests marked `'abandoned'` reneged after exceeding patience; they leave $\mathcal{W}_s(t)$ and are counted in cumulative unserved evaluation metrics alongside bypassed/unserved riders.)*
- **Unserved / Bypassed Set at stop $s$ at time $t$**:
  $$\mathcal{U}_s(t) = \{ i \in \mathcal{W}_s(t) \mid \text{status}_i = \text{'bypassed'} \lor \text{bypass\_count}_i > 0 \}$$
- **Wait Time of Request $i$**:
  - While waiting/bypassed at time $t$: $w_i(t) = \max\bigl(0,\ t - \text{created\_at}_i\bigr)$ (seconds).
  - Once served: $w_i = \text{served\_at}_i - \text{created\_at}_i$ (seconds, for $\text{status}_i = \text{'served'}$).

---

## 1. Crowd Pressure Index (`cpi`)

**Mapped to:** `crowd_snapshots.cpi` (range `[0.0, 100.0]`).

Measures crowding severity at stop $s$ at time $t$ across all **5 Objective-7 dimensions**: **density**, **wait time**, **growth rate**, **capacity shortage**, and **unserved count**.

### Inputs (from `contracts/constants.yaml`)
- $W_s(t) = |\mathcal{W}_s(t)|$: currently waiting + bypassed passengers (`crowd_snapshots.waiting`).
- $U_s(t) = |\mathcal{U}_s(t)|$: currently unserved/bypassed passengers (`crowd_snapshots.unserved`).
- $D_{\text{ref}} = 250$ (`sla.density_ref_count`): stop queue density normalization denominator.
- $H = \tau_{\text{ref}} = 900\text{ s}$ (`sla.horizon_sec`): 15-minute arrival lookahead and SLA wait reference.
- $F_{\text{floor}} = 5$ (`sla.min_available_seats_floor`): minimum seat-supply floor when no bus arrives within $H$ (or arriving buses are full).
- $C_{\text{avail}}(s, t)$: available seats on buses serving stop $s$ arriving within horizon $H$:
  $$C_{\text{avail}}(s, t) = \max\!\left(F_{\text{floor}},\ \sum_{b \in \mathcal{B}_{\le H}(s, t)} \max\bigl(0,\ \text{capacity}_b - \text{onboard\_count}_b(t)\bigr)\right)$$
  where $\mathcal{B}_{\le H}(s, t)$ is the set of active buses scheduled to reach stop $s$ within $H = 900\text{ s}$.
- $\text{wait\_p95}(s, t)$: 95th percentile wait time (seconds) across $\mathcal{W}_s(t)$ (`0.0` if $\mathcal{W}_s(t) = \emptyset$), via linear interpolation on sorted wait times.
- $g_s(t)$: positive queue growth rate (passengers/minute) over $\Delta t = \text{sla.growth\_window\_sec} = 300\text{ s}$:
  $$g_s(t) = \max\!\left(0,\ \frac{W_s(t) - W_s(t - \Delta t)}{\Delta t / 60}\right)$$
  *(Stored signed or non-negative in `crowd_snapshots.growth_rate`; $W_s(t - \Delta t)$ defaults to `0` if no snapshot exists at $t - \Delta t$.)*
- Normalization constants: $M_{\text{wait}} = \text{cpi.wait\_saturation\_multiplier} = 4.0$, $g_{\text{ref}} = \text{sla.growth\_ref\_rate\_per\_min} = 6.0\text{ pax/min}$, $U_{\text{ref}} = \text{sla.unserved\_ref\_count} = 250$.

### Normalized Terms (each in $[0, 1]$)
1. **Density**:
   $$T_{\text{density}}(s, t) = \text{clip}\!\left(\frac{W_s(t)}{D_{\text{ref}}},\ 0,\ 1\right)$$
2. **Wait time**:
   $$T_{\text{wait}}(s, t) = \text{clip}\!\left(\frac{\text{wait\_p95}(s, t)}{M_{\text{wait}} \cdot \tau_{\text{ref}}},\ 0,\ 1\right)$$
3. **Capacity shortage** (fraction of waiting queue exceeding incoming available seats; $0$ if $W_s(t) = 0$):
   $$T_{\text{shortage}}(s, t) = \begin{cases} \text{clip}\!\left(\dfrac{\max\bigl(0,\ W_s(t) - C_{\text{avail}}(s, t)\bigr)}{W_s(t)},\ 0,\ 1\right), & W_s(t) > 0 \\[8pt] 0.0, & W_s(t) = 0 \end{cases}$$
4. **Growth rate**:
   $$T_{\text{growth}}(s, t) = \text{clip}\!\left(\frac{g_s(t)}{g_{\text{ref}}},\ 0,\ 1\right)$$
5. **Unserved count**:
   $$T_{\text{unserved}}(s, t) = \text{clip}\!\left(\frac{U_s(t)}{U_{\text{ref}}},\ 0,\ 1\right)$$

### Formula
Using weights from `cpi.weights` ($0.25 + 0.15 + 0.15 + 0.20 + 0.25 = 1.00$):

$$\text{CPI}(s, t) = 100 \cdot \bigl(0.25\, T_{\text{density}}(s, t) + 0.15\, T_{\text{wait}}(s, t) + 0.15\, T_{\text{shortage}}(s, t) + 0.20\, T_{\text{growth}}(s, t) + 0.25\, T_{\text{unserved}}(s, t)\bigr)$$

### Edge Cases & Severity Bands
- If $W_s(t) = 0$ and $U_s(t) = 0$, then $\text{wait\_p95} = 0$, $g_s(t) = 0$, and $\text{CPI}(s, t) = 0.0$.
- Severity bands (`cpi.severity_bands`):
  - `[0.0, 30.0)`: **Low**
  - `[30.0, 60.0)`: **Moderate**
  - `[60.0, 80.0)`: **High**
  - `[80.0, 100.0]`: **Critical**

---

## 2. Priority Score with Aging (`priority_score`)

**Mapped to:** `queue_requests` ordering at boarding time and `GET /api/v1/queue-requests/{request_id}`.

Ranks waiting passengers so vulnerable groups board first while guaranteeing bounded wait via linear aging (preventing starvation of `general` and `student` riders).

### Base Weights $B(\text{priority\_class})$ (`priority.base_weights`)
| `priority_class` | $B$ |
| --- | ---: |
| `disabled` | `4.0` |
| `senior` | `3.0` |
| `student` | `1.5` |
| `general` | `1.0` |

### Formula
With aging rate $\alpha = \frac{1}{\text{priority.aging\_step\_sec}} = \frac{1}{300}\text{ s}^{-1}$ (+1.0 priority point per 5 minutes waited):

$$P_i(t) = B(\text{priority\_class}_i) + \frac{w_i(t)}{300}$$

### Ordering & Tie-Breaking
Passengers in $\mathcal{W}_s(t)$ are ordered for boarding by:
1. $P_i(t)$ descending
2. $\text{created\_at}_i$ ascending (FIFO)
3. `request_id` ascending (deterministic tie-break)

*(Note: After $900\text{ s}$ [15 min] of waiting, a `general` passenger reaches $1.0 + 3.0 = 4.0$, matching a newly arrived `disabled` passenger.)*

---

## 3. Average Wait Time (`avg_wait`)

**Mapped to:** `crowd_snapshots.avg_wait` and `/api/v1/admin/overview`.

### Live Queue Average Wait (at instant $t$, over $\mathcal{W}(t)$)
$$\overline{W}_{\text{live}}(t) = \begin{cases} \dfrac{1}{|\mathcal{W}(t)|} \displaystyle\sum_{i \in \mathcal{W}(t)} w_i(t), & |\mathcal{W}(t)| > 0 \\[8pt] 0.0, & |\mathcal{W}(t)| = 0 \end{cases}$$

### Served Cohort Average Wait (over window $[t_0, t_1]$)
Let $\mathcal{S}(t_0, t_1) = \{ i \in \text{queue\_requests} \mid \text{status}_i = \text{'served'} \land \text{served\_at}_i \in [t_0, t_1] \}$:

$$\overline{W}_{\text{served}}(t_0, t_1) = \begin{cases} \dfrac{1}{|\mathcal{S}|} \displaystyle\sum_{i \in \mathcal{S}} (\text{served\_at}_i - \text{created\_at}_i), & |\mathcal{S}| > 0 \\[8pt] 0.0, & |\mathcal{S}| = 0 \end{cases}$$

---

## 4. Max Wait Time (`max_wait`)

**Mapped to:** `crowd_snapshots.max_wait` and `/api/v1/admin/overview`.

For any non-empty evaluation set $\mathcal{Q}$ ($\mathcal{W}_s(t)$ for stop-level live snapshots, or $\mathcal{S}(t_0, t_1)$ for historical cohorts):

$$W_{\max}(\mathcal{Q}) = \begin{cases} \displaystyle\max_{i \in \mathcal{Q}} w_i, & \mathcal{Q} \neq \emptyset \\[6pt] 0.0, & \mathcal{Q} = \emptyset \end{cases}$$

---

## 5. Gini of Waiting Time (`wait_gini`)

**Mapped to:** `crowd_snapshots.wait_gini` and `/api/v1/admin/overview` (range `[0.0, 1.0)`).

Quantifies waiting-time inequality across passengers ($0.0$ = identical wait times; higher values indicate unfair tail starvation).

### Formula
Let $w_{(1)} \le w_{(2)} \le \dots \le w_{(n)}$ be the sorted wait times (in seconds) of evaluation set $\mathcal{Q}$ with $n = |\mathcal{Q}|$:

$$G_W(\mathcal{Q}) = \begin{cases} 0.0, & n \le 1 \ \lor\ \displaystyle\sum_{i=1}^{n} w_{(i)} = 0 \\[10pt] \dfrac{\displaystyle\sum_{i=1}^{n} (2i - n - 1)\, w_{(i)}}{n \displaystyle\sum_{i=1}^{n} w_{(i)}}, & \text{otherwise} \end{cases}$$

---

## 6. Crowd Reduction (`crowd_reduction_pct`)

**Mapped to:** `/api/v1/admin/overview` and `dispatch_recommendations.expected_impact`.

Measures percentage reduction in crowding between a baseline period/state (e.g., pre-dispatch window or non-AI baseline simulation) and the post-intervention/active window.

### Network / Stop Realized Crowd Reduction
Using mean CPI over the comparison windows $\overline{\text{CPI}}_{\text{base}}$ and $\overline{\text{CPI}}_{\text{curr}}$:

$$\Delta_{\text{CPI}}\% = \begin{cases} \dfrac{\overline{\text{CPI}}_{\text{base}} - \overline{\text{CPI}}_{\text{curr}}}{\overline{\text{CPI}}_{\text{base}}} \times 100, & \overline{\text{CPI}}_{\text{base}} > 0 \\[8pt] 0.0, & \overline{\text{CPI}}_{\text{base}} = 0 \end{cases}$$

*(Positive values indicate crowd reduction; negative values indicate crowd increase.)*

### Expected Impact Schema (`dispatch_recommendations.expected_impact` JSONB)
```json
{
  "expected_cpi_delta": -18.5,
  "expected_crowd_reduction_pct": 24.2,
  "expected_wait_reduction_sec": 210.0,
  "passengers_relieved": 42
}
```

### Dispatch Recommendation Score (`dispatch_recommendations.score` & `score_breakdown` JSONB)
When recommending reassigning bus $b$ (from `from_route_id` or depot) to target route $r$ (weights from `dispatch.score_weights`):
$$\text{score} = 100 \cdot \bigl(0.45 \cdot S_{\text{target\_cpi}} + 0.30 \cdot S_{\text{headway\_gap}} + 0.15 \cdot S_{\text{eta\_proximity}} + 0.10 \cdot S_{\text{donor\_slack}}\bigr)$$
where each component $S_{\cdot} \in [0, 1]$ is recorded in `score_breakdown`:
```json
{
  "target_cpi_norm": 0.84,
  "headway_gap_norm": 0.72,
  "eta_proximity_norm": 0.65,
  "donor_slack_norm": 0.90
}
```

---

## 7. Fleet Utilization (`fleet_utilization`)

**Mapped to:** `/api/v1/admin/overview` (aligned with `data/reference/fleet_performance.csv` KPIs: `Fleet Utilization (%)` and `Passenger load factor (%)`).

### A. Operational Fleet Utilization (`fleet_utilization_ops_pct`)
Fraction of registered fleet vehicles (`buses`) currently serving trips (`active` or `reassigned`):

$$U_{\text{ops}}(t) = \begin{cases} \dfrac{|\{b \in \text{buses} \mid \text{status}_b \in \{\text{'active'}, \text{'reassigned'}\}\}|}{|\text{buses}|} \times 100, & |\text{buses}| > 0 \\[8pt] 0.0, & |\text{buses}| = 0 \end{cases}$$

### B. Seat / Capacity Utilization — Load Factor (`fleet_utilization_cap_pct`)
Fraction of total active bus seat capacity currently occupied (using latest `bus_positions.onboard_count` per active bus):

$$U_{\text{cap}}(t) = \begin{cases} \dfrac{\displaystyle\sum_{b \in \mathcal{B}_{\text{active}}(t)} \text{onboard\_count}_b(t)}{\displaystyle\sum_{b \in \mathcal{B}_{\text{active}}(t)} \text{capacity}_b} \times 100, & \mathcal{B}_{\text{active}}(t) \neq \emptyset \\[10pt] 0.0, & \mathcal{B}_{\text{active}}(t) = \emptyset \end{cases}$$

*(Where $\mathcal{B}_{\text{active}}(t) = \{b \in \text{buses} \mid \text{status}_b \in \{\text{'active'}, \text{'reassigned'}\}\}$ and default `capacity_b = 50`.)*
