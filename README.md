# Afriland First Bank — Real-Time Risk Intelligence Dashboard

A synthetic real-time bank risk dashboard for Afriland First Bank (Cameroon, CEMAC zone).
Built with Python 3.11 · FastAPI · vanilla JS · Chart.js 4 · Tailwind CSS CDN (dark mode).
All data is synthetic, generated in-memory with numpy. No database. No authentication.

---

## 1. Setup

### a) Local (development)

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Open: http://localhost:8000

### b) Docker

```bash
docker compose up --build
```

Open: http://localhost:8000

---

## 2. Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SEED`   | `42`    | Numpy RNG seed for reproducible demo runs. Change to get different random trajectories. |

Override at runtime (Docker):

```bash
SEED=99 docker compose up
```

Or in `docker-compose.yml`:

```yaml
environment:
  - SEED=99
```

---

## 3. API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Serves the dashboard UI (`static/index.html`) |
| `GET /api/metrics` | Latest snapshot of all 5 KPIs as JSON |
| `GET /api/metrics?force_stress=<type>` | Manually trigger a stress scenario |
| `GET /api/history/{kpi_id}` | Last 60 data points for a KPI (`{timestamp, value}` list) |

Valid `kpi_id` values: `kpi1`, `kpi2`, `kpi3`, `kpi4`, `kpi5`

---

## 4. Demo — Force Stress Scenarios

Trigger any stress scenario by appending `?force_stress=<type>` to the metrics endpoint.
The dashboard will highlight the event with a pulsing red indicator in the top bar.

| Scenario | URL Parameter | Effect |
|----------|---------------|--------|
| NPL Spike | `?force_stress=npl_spike` | Gross NPLs +15–25% for 3–5 ticks |
| Liquidity Crunch | `?force_stress=liquidity_crunch` | HQLA drops −12–20% for 2–4 ticks |
| Rate Shock | `?force_stress=rate_shock` | Lending/funding spread compresses 30–50% for 3 ticks |
| Capital Erosion | `?force_stress=capital_erosion` | RWA surges +8–15% for 2–3 ticks |
| Revenue Shock | `?force_stress=revenue_shock` | NIR drops −20–30% for 2 ticks |

Example:

```bash
curl "http://localhost:8000/api/metrics?force_stress=npl_spike"
```

---

## 5. KPI Math Reference

| KPI | Primary Metric | Formula | Thresholds |
|-----|---------------|---------|------------|
| **1 — Credit Risk** | Composite (%) | `0.6 × CoR_Avoidance + 0.4 × NPL_Yield_Recovery` | CoR >3.5% → RED |
| **2 — RA-NISR** | RA-NISR (%) | `((NIS − EL_Rate) / NIS) × 100` | <40% → RED, <60% → ORANGE |
| **3 — NIR Scaling** | NIR/RWA (%) | `(NIR / RWA) × 100` | <1.0% → ORANGE |
| **4 — LCR** | LCR (%) | `(HQLA / Net_Cash_Outflows_30d) × 100` | <80% → RED, <100% → ORANGE |
| **5 — CAR** | Tier 1 CAR (%) | `(Tier1_Capital / RWA) × 100` | <8% → RED |

Sub-formulas:

```
CoR (%)              = (LLP / Avg_Gross_Loans) × 100
CoR_Avoidance (%)    = ((3.0 − CoR) / 3.0) × 100
NPL_Yield_Recovery   = Cash_Recovered / Gross_NPL_Balance × 100
EL_Rate (%)          = PD × LGD × 100     [LGD = 0.45 Basel II supervisory]
NIS (%)              = Avg_Lending_Rate − Avg_Funding_Rate
VaR_1d (99%)         = σ_portfolio × 2.326
VaR / Tier1 (%)      = VaR_1d_XAF / Tier1_Capital × 100
HHI                  = Σ(share_i²)
Diversity Index      = 1 − HHI
CAR_Total (%)        = (Tier1 + Tier2) / RWA × 100
```

---

## 6. COBAC Regulatory Thresholds

| Metric | COBAC Minimum | Basel III Standard | Afriland Baseline | RED Trigger |
|--------|--------------|-------------------|-------------------|-------------|
| LCR | 80% | 100% | ~95% | < 80% |
| Tier 1 CAR | 8% | 8.5% | ~14% | < 8% |
| Total CAR | 11.5% | 10.5% | ~16% | < 11.5% (ORANGE) |
| CoR | — | — | 3.0% | > 3.5% |
| VaR / Tier 1 | — | 5% | ~2% | > 5% |
| NPL Ratio | — | — | 10% | > 15% |

---

## 7. Synthetic Data Baselines (CEMAC mid-size commercial bank)

| Variable | Range | Unit |
|----------|-------|------|
| Gross Loans | 450–550 | XAF B |
| NPL Ratio | 8–12% | % |
| Lending Rate | 9.5–11.5% | % |
| Funding Rate | 3.5–4.5% | % |
| HQLA | 80–110 | XAF B |
| Net Cash Outflows (30d) | 85–95 | XAF B |
| Tier 1 Capital | 55–65 | XAF B |
| RWA | 380–420 | XAF B |
| NIR Annual | 18–25 | XAF B |

---

## 8. Full Glossary & Reference

Open the dashboard and click the **Reference** tab for:
- Full glossary of 30+ risk and regulatory terms
- All formula derivations with variable tables and sources
- Model descriptions, assumptions, and limitations
- Regulatory threshold comparison table (COBAC vs Basel III)

---

## File Structure

```
main.py             FastAPI backend — endpoints + background tick loop
synthetic.py        Synthetic data engine — random walk + stress events
static/index.html   Single-file dashboard — Tailwind + Chart.js
requirements.txt    Pinned Python dependencies
Dockerfile          Container build
docker-compose.yml  Service definition (SEED env var, port 8000)
README.md           This file
```
