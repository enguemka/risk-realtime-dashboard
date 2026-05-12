"""
Synthetic data engine for Afriland First Bank Risk Dashboard.
Generates realistic CEMAC-zone bank metrics using numpy random walks.
All monetary values in XAF billions.
"""

import os
import time
import numpy as np
from dataclasses import dataclass, field
from typing import Optional


SEED = int(os.getenv("SEED", 42))
rng = np.random.default_rng(SEED)


# ── Baselines (mid-point of realistic CEMAC ranges) ─────────────────────────
BASELINE = {
    "gross_loans":       500.0,   # XAF B
    "npl_ratio":         0.10,    # 10%
    "lending_rate":      0.105,   # 10.5%
    "funding_rate":      0.040,   # 4.0%
    "hqla":              95.0,    # XAF B
    "net_cash_out_30d":  90.0,    # XAF B
    "tier1_capital":     60.0,    # XAF B
    "rwa":               400.0,   # XAF B
    "nir_annual":        21.5,    # XAF B
    "pd":                0.09,    # probability of default
    "cor_baseline":      3.0,     # % — peer CEMAC long-run average
    "llp_rate":          0.028,   # loan loss provision rate (~2.8% of gross loans)
    "npl_recovery_rate": 0.18,    # 18% cash recovered from NPL balance
    "sigma_portfolio":   0.0025,  # daily return volatility (0.25%)
}


@dataclass
class StressEvent:
    kind: str
    remaining_ticks: int
    multipliers: dict = field(default_factory=dict)


# Active stress event (module-level so background task can read it)
_active_stress: Optional[StressEvent] = None

# Current state (random-walk around baselines)
_state = {k: v for k, v in BASELINE.items()}

# Pending forced stress type
_forced_stress: Optional[str] = None


STRESS_TYPES = ["npl_spike", "liquidity_crunch", "rate_shock", "capital_erosion", "revenue_shock"]


def _new_stress(kind: str) -> StressEvent:
    if kind == "npl_spike":
        factor = rng.uniform(1.15, 1.25)
        return StressEvent(kind=kind, remaining_ticks=int(rng.integers(3, 6)),
                           multipliers={"npl_ratio": factor, "llp_rate": factor * 1.05})
    elif kind == "liquidity_crunch":
        factor = rng.uniform(0.80, 0.88)
        return StressEvent(kind=kind, remaining_ticks=int(rng.integers(2, 5)),
                           multipliers={"hqla": factor})
    elif kind == "rate_shock":
        compress = rng.uniform(0.50, 0.70)   # spread compresses 30–50%
        return StressEvent(kind=kind, remaining_ticks=3,
                           multipliers={"_rate_compress": compress})
    elif kind == "capital_erosion":
        factor = rng.uniform(1.08, 1.15)
        return StressEvent(kind=kind, remaining_ticks=int(rng.integers(2, 4)),
                           multipliers={"rwa": factor})
    elif kind == "revenue_shock":
        factor = rng.uniform(0.70, 0.80)
        return StressEvent(kind=kind, remaining_ticks=2,
                           multipliers={"nir_annual": factor})
    else:
        raise ValueError(f"Unknown stress type: {kind}")


def force_stress(kind: str):
    """Called by the API to manually trigger a stress event."""
    global _forced_stress
    if kind not in STRESS_TYPES:
        raise ValueError(f"Unknown stress type '{kind}'. Valid: {STRESS_TYPES}")
    _forced_stress = kind


def _random_walk(current: float, baseline: float,
                 noise_pct: float = 0.005,
                 mean_reversion: float = 0.08) -> float:
    """Mean-reverting random walk around baseline."""
    drift = mean_reversion * (baseline - current)
    noise = rng.normal(0, abs(baseline) * noise_pct)
    return current + drift + noise


def tick() -> dict:
    """
    Advance simulation by one tick. Returns a full metrics snapshot.
    Called every 30 seconds by the background task.
    """
    global _state, _active_stress, _forced_stress

    # ── Random walk each base variable ──────────────────────────────────────
    for key in ["gross_loans", "hqla", "net_cash_out_30d", "tier1_capital", "rwa", "nir_annual"]:
        _state[key] = _random_walk(_state[key], BASELINE[key], noise_pct=0.004)

    for key in ["lending_rate", "funding_rate", "pd", "llp_rate", "npl_recovery_rate", "sigma_portfolio"]:
        _state[key] = _random_walk(_state[key], BASELINE[key], noise_pct=0.006)

    _state["npl_ratio"] = _random_walk(_state["npl_ratio"], BASELINE["npl_ratio"], noise_pct=0.005)

    # Clamp to realistic CEMAC ranges
    _state["gross_loans"]       = np.clip(_state["gross_loans"],       450.0,  550.0)
    _state["npl_ratio"]         = np.clip(_state["npl_ratio"],         0.08,   0.12)
    _state["lending_rate"]      = np.clip(_state["lending_rate"],      0.095,  0.115)
    _state["funding_rate"]      = np.clip(_state["funding_rate"],      0.035,  0.045)
    _state["hqla"]              = np.clip(_state["hqla"],              80.0,   110.0)
    _state["net_cash_out_30d"]  = np.clip(_state["net_cash_out_30d"],  85.0,   95.0)
    _state["tier1_capital"]     = np.clip(_state["tier1_capital"],     55.0,   65.0)
    _state["rwa"]               = np.clip(_state["rwa"],               380.0,  420.0)
    _state["nir_annual"]        = np.clip(_state["nir_annual"],        18.0,   25.0)
    _state["pd"]                = np.clip(_state["pd"],                0.06,   0.14)
    _state["llp_rate"]          = np.clip(_state["llp_rate"],          0.010,  0.060)
    _state["npl_recovery_rate"] = np.clip(_state["npl_recovery_rate"], 0.08,   0.35)
    _state["sigma_portfolio"]   = np.clip(_state["sigma_portfolio"],   0.001,  0.006)

    # ── Stress event logic ───────────────────────────────────────────────────
    stress_info = {"stress": False, "type": None}

    # Handle forced stress
    if _forced_stress is not None:
        _active_stress = _new_stress(_forced_stress)
        _forced_stress = None

    # Probabilistic stress trigger (if none active)
    if _active_stress is None and rng.random() < 0.08:
        kind = STRESS_TYPES[int(rng.integers(0, len(STRESS_TYPES)))]
        _active_stress = _new_stress(kind)

    # Apply active stress
    if _active_stress is not None:
        stress_info = {"stress": True, "type": _active_stress.kind}
        mults = _active_stress.multipliers

        if "npl_ratio" in mults:
            _state["npl_ratio"] = min(_state["npl_ratio"] * mults["npl_ratio"], 0.35)
        if "llp_rate" in mults:
            _state["llp_rate"] = min(_state["llp_rate"] * mults["llp_rate"], 0.12)
        if "hqla" in mults:
            _state["hqla"] = max(_state["hqla"] * mults["hqla"], 55.0)
        if "rwa" in mults:
            _state["rwa"] = min(_state["rwa"] * mults["rwa"], 520.0)
        if "nir_annual" in mults:
            _state["nir_annual"] = max(_state["nir_annual"] * mults["nir_annual"], 10.0)

        _active_stress.remaining_ticks -= 1
        if _active_stress.remaining_ticks <= 0:
            _active_stress = None

    # ── Compute working variables ────────────────────────────────────────────
    rate_compress = 1.0
    if _active_stress and "_rate_compress" in (_active_stress.multipliers if _active_stress else {}):
        rate_compress = _active_stress.multipliers["_rate_compress"]

    gross_loans      = _state["gross_loans"]
    npl_ratio        = _state["npl_ratio"]
    lending_rate     = _state["lending_rate"] * rate_compress if stress_info["type"] == "rate_shock" else _state["lending_rate"]
    funding_rate     = _state["funding_rate"] / rate_compress if stress_info["type"] == "rate_shock" else _state["funding_rate"]
    hqla             = _state["hqla"]
    net_cash_out_30d = _state["net_cash_out_30d"]
    tier1_capital    = _state["tier1_capital"]
    rwa              = _state["rwa"]
    nir_annual       = _state["nir_annual"]
    pd               = _state["pd"]
    llp_rate         = _state["llp_rate"]
    npl_recovery_rate = _state["npl_recovery_rate"]
    sigma_portfolio  = _state["sigma_portfolio"]

    lgd = 0.45  # Basel II supervisory for unsecured
    tier2_pct = rng.uniform(0.015, 0.025)
    tier2_capital = rwa * tier2_pct

    # NPL balance
    gross_npl_balance = gross_loans * npl_ratio

    # ── KPI 1 — CoR Avoidance & NPL Yield Recovery ──────────────────────────
    loan_loss_provisions = gross_loans * llp_rate
    avg_gross_loans = gross_loans  # simplified: avg ≈ current
    cor = (loan_loss_provisions / avg_gross_loans) * 100  # % annualized

    cor_baseline_pct = 3.0
    cor_avoidance = ((cor_baseline_pct - cor) / cor_baseline_pct) * 100

    cash_recovered = gross_npl_balance * npl_recovery_rate
    npl_yield_recovery = (cash_recovered / gross_npl_balance) * 100 if gross_npl_balance > 0 else 0.0

    kpi1_composite = 0.6 * cor_avoidance + 0.4 * npl_yield_recovery

    # KPI 1 alerts & status
    kpi1_alerts = []
    if cor > 3.5:
        kpi1_alerts.append({"msg": "CoR exceeds CEMAC stress threshold", "severity": "red"})
    elif cor_avoidance < 0:
        kpi1_alerts.append({"msg": "CoR has deteriorated vs baseline", "severity": "orange"})
    if npl_yield_recovery < 15:
        kpi1_alerts.append({"msg": "Recovery rate below peer median", "severity": "orange"})

    if cor > 3.5:
        kpi1_status = "red"
    elif cor_avoidance < 0 or npl_yield_recovery < 15:
        kpi1_status = "orange"
    else:
        kpi1_status = "green"

    # ── KPI 2 — RA-NISR ─────────────────────────────────────────────────────
    nis = (lending_rate - funding_rate) * 100  # convert to %
    el_rate = pd * lgd * 100  # %
    ra_nisr = ((nis - el_rate) / nis) * 100 if nis > 0 else 0.0

    # Parametric VaR (1-day, 99%)
    z_99 = 2.326
    var_1d_pct = sigma_portfolio * z_99  # as fraction
    var_1d_xaf = avg_gross_loans * var_1d_pct  # XAF B
    var_as_pct_tier1 = (var_1d_xaf / tier1_capital) * 100

    kpi2_alerts = []
    if ra_nisr < 40:
        kpi2_alerts.append({"msg": "Spread critically compressed", "severity": "red"})
    elif ra_nisr < 60:
        kpi2_alerts.append({"msg": "Spread thin after credit costs", "severity": "orange"})
    if var_as_pct_tier1 > 5:
        kpi2_alerts.append({"msg": "VaR exceeds 5% of Tier 1 capital", "severity": "red"})

    if ra_nisr < 40 or var_as_pct_tier1 > 5:
        kpi2_status = "red"
    elif ra_nisr < 60:
        kpi2_status = "orange"
    else:
        kpi2_status = "green"

    # ── KPI 3 — NIR Scaling Factor ───────────────────────────────────────────
    # Split NIR into 4 streams (random shares summing to 1)
    raw_shares = rng.dirichlet([3.0, 2.0, 2.5, 1.5])  # fee, fx, mobile, trade
    nir_streams = {
        "fee_income":     nir_annual * raw_shares[0],
        "fx_commissions": nir_annual * raw_shares[1],
        "mobile_money":   nir_annual * raw_shares[2],
        "trade_finance":  nir_annual * raw_shares[3],
    }
    shares = raw_shares  # already sums to 1
    hhi_complement = 1 - float(np.sum(shares ** 2))

    nir_scaling_factor = (nir_annual / rwa) * 100

    kpi3_alerts = []
    if hhi_complement > 0.60:
        kpi3_alerts.append({"msg": "Single-stream NIR dependency", "severity": "red"})
    elif hhi_complement > 0.40:
        kpi3_alerts.append({"msg": "Revenue stream concentration risk", "severity": "orange"})
    if nir_scaling_factor < 1.0:
        kpi3_alerts.append({"msg": "NIR/RWA below efficiency floor", "severity": "orange"})

    # Note: higher HHI complement = more diverse (good), but the alert triggers on HIGH values
    # Re-reading spec: "NIR_Diversity_Index > 0.60 → RED Single-stream NIR dependency"
    # This is the HHI complement — a value close to 1 means DIVERSE, not concentrated.
    # The spec seems inverted — let's interpret it as the raw HHI (concentration):
    # Actually re-reading: HHI_complement = 1 − Σ(share_i²). Higher = more diverse.
    # But the alerts say > 0.40 → concentration risk and > 0.60 → single-stream dependency.
    # That's contradictory for a diversity index. Let me check:
    # If we have 4 equal streams: each share=0.25, Σ(share²)=0.25, complement=0.75
    # If one stream dominates (say 0.97): Σ(share²)≈0.94, complement≈0.06
    # So HIGH complement = diverse, LOW complement = concentrated.
    # The spec alerts must be referencing the raw HHI (Σ share²), not the complement.
    # Let me use HHI = Σ(share_i²) for the alerts, and show complement as diversity index.
    hhi_raw = float(np.sum(shares ** 2))
    # Reset: alert on high HHI (concentration), not on high complement
    kpi3_alerts = []
    if hhi_raw > 0.60:
        kpi3_alerts.append({"msg": "Single-stream NIR dependency", "severity": "red"})
    elif hhi_raw > 0.40:
        kpi3_alerts.append({"msg": "Revenue stream concentration risk", "severity": "orange"})
    if nir_scaling_factor < 1.0:
        kpi3_alerts.append({"msg": "NIR/RWA below efficiency floor", "severity": "orange"})

    if hhi_raw > 0.60:
        kpi3_status = "red"
    elif hhi_raw > 0.40 or nir_scaling_factor < 1.0:
        kpi3_status = "orange"
    else:
        kpi3_status = "green"

    # ── KPI 4 — LCR ─────────────────────────────────────────────────────────
    lcr = (hqla / net_cash_out_30d) * 100

    kpi4_alerts = []
    if lcr < 80:
        kpi4_alerts.append({"msg": "COBAC LCR breach — regulatory action threshold", "severity": "red"})
    elif lcr < 100:
        kpi4_alerts.append({"msg": "Above COBAC floor but below Basel III standard", "severity": "orange"})

    if lcr < 80:
        kpi4_status = "red"
    elif lcr < 100:
        kpi4_status = "orange"
    else:
        kpi4_status = "green"

    # ── KPI 5 — CAR ─────────────────────────────────────────────────────────
    car_tier1 = (tier1_capital / rwa) * 100
    car_total = ((tier1_capital + tier2_capital) / rwa) * 100

    kpi5_alerts = []
    if car_tier1 < 8:
        kpi5_alerts.append({"msg": "Tier 1 CAR breach — COBAC minimum", "severity": "red"})
    if car_total < 11.5:
        kpi5_alerts.append({"msg": "Total CAR below COBAC conservation buffer", "severity": "orange"})

    if car_tier1 < 8:
        kpi5_status = "red"
    elif car_total < 11.5:
        kpi5_status = "orange"
    else:
        kpi5_status = "green"

    # ── Build snapshot ───────────────────────────────────────────────────────
    timestamp = time.time()

    snapshot = {
        "timestamp": timestamp,
        "stress_active": stress_info["stress"],
        "stress_type": stress_info["type"],
        "kpis": {
            "kpi1": {
                "id": "kpi1",
                "name": "CoR Avoidance & NPL Yield Recovery",
                "short_name": "Credit Risk",
                "value": round(kpi1_composite, 2),
                "unit": "%",
                "status": kpi1_status,
                "alerts": kpi1_alerts,
                "stress_active": stress_info["type"] in ["npl_spike"] if stress_info["stress"] else False,
                "sub_metrics": {
                    "cor":                round(cor, 2),
                    "cor_avoidance":      round(cor_avoidance, 2),
                    "npl_yield_recovery": round(npl_yield_recovery, 2),
                    "composite":          round(kpi1_composite, 2),
                    "gross_loans_xaf_b":  round(gross_loans, 1),
                    "gross_npl_xaf_b":    round(gross_npl_balance, 1),
                    "llp_xaf_b":          round(loan_loss_provisions, 1),
                    "cash_recovered_xaf_b": round(cash_recovered, 1),
                    "npl_ratio_pct":      round(npl_ratio * 100, 2),
                },
            },
            "kpi2": {
                "id": "kpi2",
                "name": "Risk-Adjusted Net Interest Spread Ratio",
                "short_name": "RA-NISR",
                "value": round(ra_nisr, 2),
                "unit": "%",
                "status": kpi2_status,
                "alerts": kpi2_alerts,
                "stress_active": stress_info["type"] in ["rate_shock"] if stress_info["stress"] else False,
                "sub_metrics": {
                    "nis_pct":            round(nis, 2),
                    "el_rate_pct":        round(el_rate, 2),
                    "ra_nisr_pct":        round(ra_nisr, 2),
                    "pd_pct":             round(pd * 100, 2),
                    "lgd_pct":            round(lgd * 100, 1),
                    "var_1d_xaf_b":       round(var_1d_xaf, 3),
                    "var_as_pct_tier1":   round(var_as_pct_tier1, 2),
                    "lending_rate_pct":   round(lending_rate * 100, 2),
                    "funding_rate_pct":   round(funding_rate * 100, 2),
                },
            },
            "kpi3": {
                "id": "kpi3",
                "name": "Non-Interest Revenue Scaling Factor",
                "short_name": "NIR Scaling",
                "value": round(nir_scaling_factor, 2),
                "unit": "%",
                "status": kpi3_status,
                "alerts": kpi3_alerts,
                "stress_active": stress_info["type"] in ["revenue_shock"] if stress_info["stress"] else False,
                "sub_metrics": {
                    "nir_scaling_factor_pct":  round(nir_scaling_factor, 2),
                    "nir_diversity_index":     round(hhi_complement, 4),
                    "hhi_concentration":       round(hhi_raw, 4),
                    "nir_total_xaf_b":         round(nir_annual, 1),
                    "rwa_xaf_b":               round(rwa, 1),
                    "fee_income_xaf_b":        round(float(nir_streams["fee_income"]), 1),
                    "fx_commissions_xaf_b":    round(float(nir_streams["fx_commissions"]), 1),
                    "mobile_money_xaf_b":      round(float(nir_streams["mobile_money"]), 1),
                    "trade_finance_xaf_b":     round(float(nir_streams["trade_finance"]), 1),
                },
            },
            "kpi4": {
                "id": "kpi4",
                "name": "Liquidity Coverage Ratio (CEMAC-Adapted)",
                "short_name": "LCR",
                "value": round(lcr, 2),
                "unit": "%",
                "status": kpi4_status,
                "alerts": kpi4_alerts,
                "stress_active": stress_info["type"] in ["liquidity_crunch"] if stress_info["stress"] else False,
                "sub_metrics": {
                    "lcr_pct":              round(lcr, 2),
                    "hqla_xaf_b":           round(hqla, 1),
                    "net_cash_out_xaf_b":   round(net_cash_out_30d, 1),
                    "cobac_floor_pct":      80.0,
                    "basel3_standard_pct":  100.0,
                },
            },
            "kpi5": {
                "id": "kpi5",
                "name": "Capital Adequacy Ratio (CEMAC-Adapted)",
                "short_name": "CAR",
                "value": round(car_tier1, 2),
                "unit": "%",
                "status": kpi5_status,
                "alerts": kpi5_alerts,
                "stress_active": stress_info["type"] in ["capital_erosion"] if stress_info["stress"] else False,
                "sub_metrics": {
                    "car_tier1_pct":      round(car_tier1, 2),
                    "car_total_pct":      round(car_total, 2),
                    "tier1_xaf_b":        round(tier1_capital, 1),
                    "tier2_xaf_b":        round(tier2_capital, 1),
                    "rwa_xaf_b":          round(rwa, 1),
                    "cobac_tier1_min":    8.0,
                    "cobac_total_min":    11.5,
                },
            },
        },
    }

    return snapshot
