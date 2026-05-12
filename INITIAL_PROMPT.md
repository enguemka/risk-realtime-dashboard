# Afriland First Bank — Real-Time Risk Intelligence Dashboard
## Complete Build Prompt (with all iterations applied)

---

## Project Overview

Build a **real-time synthetic bank risk dashboard** for Afriland First Bank (Cameroon, CEMAC zone), designed for **top management consumption**. The application must be production-ready for a demo environment — no database, no authentication, all data generated in-memory using numpy random walks calibrated to realistic CEMAC mid-size commercial bank parameters.

**Stack:**
- Python 3.11 + FastAPI (backend)
- Vanilla JS + Chart.js 4 (CDN) + Tailwind CSS (CDN, dark mode) — single HTML file, no build step
- Docker + docker-compose for containerized deployment
- SEED environment variable for reproducible runs

---

## File Structure

```
main.py              FastAPI backend — 3 API endpoints + 30s background tick loop
synthetic.py         Synthetic data engine — Ornstein-Uhlenbeck random walk + stress events
static/index.html    Single-file dashboard — full management UI
requirements.txt     fastapi==0.111.0, uvicorn[standard]==0.29.0, numpy==1.26.4
Dockerfile           python:3.11-slim, EXPOSE 8000
docker-compose.yml   Port 8000:8000, SEED=42 env var, restart unless-stopped
README.md            Setup, API docs, KPI math reference, COBAC thresholds
```

---

## Backend — `main.py`

Three endpoints:

| Endpoint | Description |
|----------|-------------|
| `GET /` | Serves `static/index.html` |
| `GET /api/metrics` | Latest snapshot of all 5 KPIs as JSON |
| `GET /api/metrics?force_stress=<type>` | Trigger a stress scenario, returns updated snapshot |
| `GET /api/history/{kpi_id}` | Last 60 data points `[{timestamp, value}]` |

Valid `kpi_id` values: `kpi1`, `kpi2`, `kpi3`, `kpi4`, `kpi5`

Valid `force_stress` types: `npl_spike`, `liquidity_crunch`, `rate_shock`, `capital_erosion`, `revenue_shock`

**Startup:** Run 5 ticks immediately on startup so history is never empty on first page load. Then launch background asyncio task firing every 30 seconds.

**Storage:** Per-KPI `deque(maxlen=60)` in memory. No persistence across restarts.

---

## Synthetic Engine — `synthetic.py`

### Design

- Numpy `default_rng(SEED)` — SEED read from environment variable, default 42
- All monetary values in **XAF billions**
- Mean-reverting random walk (Ornstein-Uhlenbeck): `drift = θ(μ − x)` with θ=0.08, noise ~0.4–0.6% of baseline
- 8% per-tick probability of a random stress event (if none already active)
- `force_stress(kind)` API for manual triggering via query param

### CEMAC Baselines

| Variable | Baseline | CEMAC Range | Unit |
|----------|----------|-------------|------|
| Gross Loans | 500.0 | 450–550 | XAF B |
| NPL Ratio | 10% | 8–12% | % |
| Lending Rate | 10.5% | 9.5–11.5% | % |
| Funding Rate | 4.0% | 3.5–4.5% | % |
| HQLA | 95.0 | 80–110 | XAF B |
| Net Cash Outflows (30d) | 90.0 | 85–95 | XAF B |
| Tier 1 Capital | 60.0 | 55–65 | XAF B |
| RWA | 400.0 | 380–420 | XAF B |
| NIR Annual | 21.5 | 18–25 | XAF B |
| PD | 9% | 6–14% | % |
| LLP Rate | 2.8% | 1.0–6.0% | % |
| NPL Recovery Rate | 18% | 8–35% | % |
| Portfolio σ (daily) | 0.25% | 0.1–0.6% | % |

### Stress Events (`StressEvent` dataclass)

Each event has `kind`, `remaining_ticks`, `multipliers` dict:

| Type | Effect | Duration |
|------|--------|----------|
| `npl_spike` | NPL ratio ×1.15–1.25, LLP ×1.15–1.31 | 3–5 ticks |
| `liquidity_crunch` | HQLA ×0.80–0.88 | 2–4 ticks |
| `rate_shock` | Lending rate ×compress (0.50–0.70), Funding rate ÷compress | 3 ticks |
| `capital_erosion` | RWA ×1.08–1.15 | 2–3 ticks |
| `revenue_shock` | NIR ×0.70–0.80 | 2 ticks |

### KPI Formulas

**KPI 1 — Credit Risk (CoR Avoidance & NPL Yield Recovery)**
```
CoR (%)            = (LLP / Avg_Gross_Loans) × 100
CoR_Avoidance (%)  = ((3.0 − CoR) / 3.0) × 100
NPL_Yield_Recovery = (Cash_Recovered / Gross_NPL_Balance) × 100
Composite          = 0.6 × CoR_Avoidance + 0.4 × NPL_Yield_Recovery

Status: RED if CoR > 3.5%; ORANGE if CoR_Avoidance < 0% or NPL_Recovery < 15%
```

**KPI 2 — RA-NISR (Market / IRR Risk)**
```
NIS (%)            = (Lending_Rate − Funding_Rate) × 100
EL_Rate (%)        = PD × LGD × 100   [LGD = 0.45 Basel II supervisory]
RA-NISR (%)        = ((NIS − EL_Rate) / NIS) × 100
VaR_1d (99%)       = σ_portfolio × 2.326
VaR / Tier1 (%)    = VaR_1d_XAF / Tier1_Capital × 100

Status: RED if RA-NISR < 40% or VaR/Tier1 > 5%; ORANGE if RA-NISR < 60%
```

**KPI 3 — NIR Scaling Factor (Operational / Revenue)**
```
NIR streams: Fee Income, FX Commissions, Mobile Money, Trade Finance
  (shares drawn from Dirichlet([3.0, 2.0, 2.5, 1.5]))
HHI              = Σ(share_i²)
Diversity Index  = 1 − HHI
NIR_Scaling (%)  = (NIR_Annual / RWA) × 100

Status: RED if HHI > 0.60; ORANGE if HHI > 0.40 or NIR/RWA < 1.0%
Note: Alert on raw HHI (concentration), not on diversity complement.
```

**KPI 4 — LCR (Liquidity)**
```
LCR (%) = (HQLA / Net_Cash_Outflows_30d) × 100

Status: RED if LCR < 80% (COBAC breach); ORANGE if LCR < 100% (below Basel III)
```

**KPI 5 — CAR (Capital Adequacy)**
```
Tier1_CAR (%) = (Tier1_Capital / RWA) × 100
Total_CAR (%) = ((Tier1 + Tier2) / RWA) × 100
  [Tier2 sampled at 1.5–2.5% of RWA per tick]

Status: RED if Tier1 < 8%; ORANGE if Total CAR < 11.5%
```

### Snapshot JSON Structure

```json
{
  "timestamp": 1234567890.123,
  "stress_active": false,
  "stress_type": null,
  "kpis": {
    "kpi1": {
      "id": "kpi1",
      "name": "CoR Avoidance & NPL Yield Recovery",
      "short_name": "Credit Risk",
      "value": 12.34,
      "unit": "%",
      "status": "green",
      "alerts": [],
      "stress_active": false,
      "sub_metrics": {
        "cor": 2.81, "cor_avoidance": 6.33, "npl_yield_recovery": 21.5,
        "composite": 12.34, "gross_loans_xaf_b": 502.1, "gross_npl_xaf_b": 50.2,
        "llp_xaf_b": 14.1, "cash_recovered_xaf_b": 10.8, "npl_ratio_pct": 9.99
      }
    }
    // ... kpi2, kpi3, kpi4, kpi5 similarly structured
  }
}
```

---

## COBAC Regulatory Thresholds

| Metric | COBAC Minimum | Basel III Standard | RED Trigger |
|--------|--------------|-------------------|-------------|
| LCR | 80% | 100% | < 80% |
| Tier 1 CAR | 8% | 8.5% | < 8% |
| Total CAR | 11.5% | 10.5% | < 11.5% (ORANGE) |
| CoR | — | — | > 3.5% |
| VaR / Tier 1 | — | 5% | > 5% |

---

## Frontend — `static/index.html`

Single HTML file. No build step. Tailwind CDN (dark mode) + Chart.js 4 CDN.

### Layout

```
Fixed top bar:      Logo | Live clock (HH:MM:SS) | Stress pulse indicator | Live badge
Fixed tab bar:      [Dashboard] [Reference]
Main content:
  Dashboard tab:
    Stress action banner (hidden unless stress active)
    Executive portfolio status strip
    Navigation hint row
    5 KPI cards (1 row, 5 columns on lg)
    Drill-down panel (below cards, expands on card click)
  Reference tab:
    Full glossary, formula derivations, regulatory tables, model assumptions
```

### UX Requirements (All Applied)

#### 1. KPI 1 Active by Default
On page load, KPI 1 (`kpi1`) is pre-expanded — the drill-down panel opens automatically and `card-kpi1` receives the `.card-active` CSS class.

#### 2. Navigation Cues
- **Chevron icon** (▼) in top-right of each KPI card, rotates 180° when card is active (CSS transition)
- **Hint text row** above cards: `"Select a KPI card to drill into executive insight, metrics, charts, and alerts — click again to collapse."`
- **Active card highlight**: `.card-active` applies `background: #1e293b` and `box-shadow: 0 0 0 1px rgba(99,102,241,.4)`
- Card hover lifts 3px with shadow

#### 3. Info Tooltips on All Sub-Metric Numbers
Every numeric value in the drill-down sub-metrics grid has a CSS-only tooltip (`.tip-wrap` / `.tip-box` pattern, hover-triggered). Tooltip content describes what the metric is, its formula source, and its significance. No JS required. Tooltip appears above the value with a downward arrow caret. 30+ tooltips covering all sub-metrics across all 5 KPIs.

#### 4. Executive Portfolio Status Strip
Horizontal strip directly above KPI cards:
- Label: `PORTFOLIO HEALTH`
- Three colored dot counters: green (N Healthy), orange (N Watch), red (N Alert)
- Italic summary sentence (e.g., "All systems nominal." / "2 indicators require attention.")
- Updates every refresh cycle

#### 5. Stress Action Banner
Red-tinted banner below tab bar, hidden by default. Shows when `stress_active = true`:
- Warning triangle SVG icon
- Management action text from `STRESS_ACTIONS` map:
  - `npl_spike`: "NPL Spike active — Credit Risk & Provisioning teams to review collateral coverage and tighten underwriting criteria immediately."
  - `liquidity_crunch`: "Liquidity Crunch active — Treasury to activate contingency funding plan; prepare to repo eligible HQLA to restore buffer."
  - `rate_shock`: "Rate Shock active — ALM Committee to convene; review fixed-rate loan book exposure and repricing gap immediately."
  - `capital_erosion`: "Capital Erosion active — CFO to assess RWA drivers; evaluate dividend suspension and Tier 2 issuance options."
  - `revenue_shock`: "Revenue Shock active — Business lines to accelerate fee income recovery; review NIR pipeline and product repricing."
- Banner uses CSS `.stress-banner` / `.stress-banner.show` toggle

#### 6. Threshold Progress Bars on KPI Cards
Each card has a 4px colored progress bar at the bottom showing proximity to the regulatory threshold:

```javascript
const KPI_PROGRESS = {
  kpi1: { min: -30, max: 30,  threshold: 0   },  // breakeven
  kpi2: { min: 0,   max: 100, threshold: 60  },  // 60% target
  kpi3: { min: 0,   max: 10,  threshold: 1.0 },  // 1% floor
  kpi4: { min: 60,  max: 140, threshold: 80  },  // COBAC 80%
  kpi5: { min: 0,   max: 25,  threshold: 8   },  // COBAC 8%
};
```

- Fill width = `(value − min) / (max − min) × 100%` clamped to 0–100%
- Fill color: green (healthy) / orange / red matching KPI status
- Threshold marker: 2px vertical tick at `(threshold − min) / (max − min) × 100%` position
- Below bar: `±X.X%` delta badge vs threshold + label ("vs COBAC 80%", etc.)

#### 7. Alert Count Dot Badge on Cards
Red pill badge (`.alert-dot`) in bottom-right of each card, hidden when `alerts.length === 0`. Shows `! N alert(s)` count. Styled as `background: rgba(239,68,68,.18); color: #ef4444`.

#### 8. Sub-Metric Value Color-Coding
All sub-metric numbers in drill-down panels are color-coded via `subMetricColor(key, val)`:

```javascript
const SUB_THRESHOLDS = {
  cor:              { lo: [3.5, Infinity],  or: [3.0, 3.5],    dir: 'low'  },
  cor_avoidance:    { lo: [-Infinity, 0],   or: [0, 5],         dir: 'high' },
  npl_ratio_pct:    { lo: [15, Infinity],   or: [10, 15],       dir: 'low'  },
  npl_yield_recovery:{ lo: [-Infinity, 10], or: [10, 15],       dir: 'high' },
  ra_nisr_pct:      { lo: [-Infinity, 40],  or: [40, 60],       dir: 'high' },
  var_as_pct_tier1: { lo: [5, Infinity],    or: [3, 5],         dir: 'low'  },
  nis_pct:          { lo: [-Infinity, 3],   or: [3, 5],         dir: 'high' },
  nir_scaling_factor_pct: { lo: [-Infinity, 1.0], or: [1.0, 1.5], dir: 'high' },
  hhi_concentration:{ lo: [0.6, Infinity],  or: [0.4, 0.6],    dir: 'low'  },
  lcr_pct:          { lo: [-Infinity, 80],  or: [80, 100],      dir: 'high' },
  car_tier1_pct:    { lo: [-Infinity, 8],   or: [8, 10],        dir: 'high' },
  car_total_pct:    { lo: [-Infinity, 11.5],or: [11.5, 13],     dir: 'high' },
  pd_pct:           { lo: [12, Infinity],   or: [9, 12],        dir: 'low'  },
};
```

Returns `'val-red'` | `'val-orange'` | `'val-green'` | `''` CSS class applied directly to the number span.

#### 9. Executive Insight Box
Replaces formulas as the **default view** in each drill-down panel. A colored callout box (`insight-box insight-{green|orange|red}`) at the top of the drill-down with 2–3 sentences of plain-language management commentary generated by `getInsight(kpiId, kpi)`.

Example insight logic per KPI:
- **KPI1**: References CoR vs 3.0% baseline, NPL recovery rate, composite score — flags if provisioning is elevated or recovery is lagging
- **KPI2**: Discusses spread compression relative to EL, VaR as % of Tier 1, rate shock risk
- **KPI3**: Comments on NIR/RWA efficiency, HHI concentration, largest stream dominance
- **KPI4**: Frames HQLA buffer vs COBAC floor and Basel III standard, cash outflow coverage
- **KPI5**: Addresses Tier1 headroom above COBAC 8%, total CAR vs 11.5% conservation buffer

#### 10. Collapsible Formula Section
Formulas are hidden by default below the insight + metrics table. A clickable `.formula-toggle` row ("▶ Show Formulas") expands a `.formula-section` via CSS `max-height` transition. Collapsed = `max-height: 0`; expanded = `max-height: 600px`. Arrow rotates 90° on open.

#### 11. Taller Charts + Threshold Line
Chart containers: `height: 200px` (was 140px). KPI1 chart includes a horizontal dashed threshold line at y=0 (breakeven) using Chart.js annotation-style dataset:
```javascript
{ data: Array(pts.length).fill(0), borderColor:'rgba(239,68,68,.45)',
  borderDash:[4,4], borderWidth:1, pointRadius:0, fill:false }
```

### JavaScript Architecture

```javascript
// Polling
setInterval(fetchMetrics, 30000);
fetchMetrics(); // immediate on load

// On load: open KPI1 by default
window.addEventListener('DOMContentLoaded', () => { togglePanel('kpi1'); });

// Card toggle
let activePanel = null;
function togglePanel(id) { /* opens/closes accordion, manages card-active class */ }

// Chart management
const charts = {};  // keyed by kpi_id
function buildChart(id, history) { /* creates/updates Chart.js line chart */ }

// Stress handling
function handleStress(data) {
  // Shows/hides stress indicator in top bar
  // Shows/hides stress-banner with action text
  // Applies stress-glow CSS to affected KPI card
}

// Executive strip
function updateExecStrip(kpis) {
  // Counts green/orange/red KPIs, updates dot counters
  // Generates summary sentence
}

// Progress bars
function updateCard(id, kpi, prev) {
  // Updates value, badge, trend arrow, progress bar width+color,
  // threshold marker position, delta text, alert dot
}
```

### CSS Design Tokens

```css
:root {
  --green:  #10b981;
  --orange: #f59e0b;
  --red:    #ef4444;
  --text:   #f1f5f9;
  --muted:  #94a3b8;
}
body { background: #030712; }
```

Key CSS classes:
```css
.kpi-card         — base card: bg-gray-900, border-2, rounded-xl, cursor-pointer
.card-active      — expanded: bg:#1e293b, indigo ring shadow
.kpi-bar-track    — 4px height, bg:#1f2937, border-radius full
.kpi-bar-fill     — animated width + color (transition: width .6s, background .4s)
.kpi-bar-mark     — 2px×10px threshold tick, bg:#64748b
.alert-dot        — red pill badge, rgba(239,68,68,.18)
.insight-box      — border-left:3px solid, colored bg/text per status
.val-green/orange/red — color overrides for sub-metric numbers
.formula-toggle   — indigo uppercase label, cursor:pointer
.formula-section  — max-height:0 collapsed, max-height:600px expanded
.stress-banner    — hidden by default, display:flex when .show applied
.exec-strip       — dark pill row above KPI cards
.tip-wrap/.tip-box — CSS-only hover tooltip, appears above with caret
.chart-wrap       — position:relative; height:200px
.badge-green/orange/red — colored status pill on card
.pulse            — keyframe animation for live/stress dots
```

---

## Docker Setup

**`requirements.txt`:**
```
fastapi==0.111.0
uvicorn[standard]==0.29.0
numpy==1.26.4
```

**`Dockerfile`:**
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**`docker-compose.yml`:**
```yaml
version: "3.9"
services:
  dashboard:
    build: .
    ports:
      - "8000:8000"
    environment:
      - SEED=42
    restart: unless-stopped
```

### Run Commands

```bash
# Local dev
pip install -r requirements.txt
uvicorn main:app --reload

# Docker
docker compose up --build -d

# Force stress scenario via curl
curl "http://localhost:8000/api/metrics?force_stress=npl_spike"
curl "http://localhost:8000/api/metrics?force_stress=liquidity_crunch"
curl "http://localhost:8000/api/metrics?force_stress=rate_shock"
curl "http://localhost:8000/api/metrics?force_stress=capital_erosion"
curl "http://localhost:8000/api/metrics?force_stress=revenue_shock"
```

---

## Reference Tab Content

The Reference tab contains:
1. **Full Glossary** — 30+ risk and regulatory terms (CoR, LLP, HQLA, NIS, EL Rate, PD, LGD, VaR, HHI, RWA, Tier1/Tier2, COBAC, CEMAC, etc.)
2. **Formula Derivations** — full variable tables and sources for each KPI
3. **Regulatory Threshold Comparison** — COBAC vs Basel III table
4. **Model Assumptions & Limitations** — synthetic data disclaimers, Ornstein-Uhlenbeck description, Dirichlet sampling note
5. **Data Ranges** — CEMAC synthetic baseline ranges table

---

## Change Log (Iterations Applied)

| # | Change | Scope |
|---|--------|-------|
| 1 | KPI 1 active/expanded by default on page load | `index.html` JS |
| 2 | Chevron icons on cards + rotation animation | `index.html` CSS/HTML |
| 3 | Navigation hint text above KPI grid | `index.html` HTML |
| 4 | Active card highlight (indigo ring, darker bg) | `index.html` CSS |
| 5 | CSS-only info tooltips on all 30+ sub-metric numbers | `index.html` HTML/CSS |
| 6 | Executive portfolio status strip (green/orange/red counters) | `index.html` HTML/JS |
| 7 | Stress action banner with management text per stress type | `index.html` HTML/CSS/JS |
| 8 | Threshold progress bars + ±delta badge on every KPI card | `index.html` HTML/CSS/JS |
| 9 | Sub-metric value color-coding (red/orange/green per threshold) | `index.html` JS/CSS |
| 10 | Alert count dot badge on KPI cards | `index.html` HTML/CSS/JS |
| 11 | Executive insight box as default view in drill-down | `index.html` JS/CSS |
| 12 | Collapsible formula section (hidden by default) | `index.html` HTML/CSS/JS |
| 13 | Taller charts (200px) + threshold line on KPI1 chart | `index.html` JS/CSS |
| 14 | HHI alert logic fix — alert on raw HHI (concentration), not complement | `synthetic.py` |
