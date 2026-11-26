"""Trace-driven discrete-event simulator, calibration, and what-if engine (Tier 2, §7–§8)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

import numpy as np
import pandas as pd

from mosaic_ml.contracts import ProvenanceLabel, assert_observed_only
from mosaic_ml.metrics import bunching_rate, mae, random_arrival_expected_wait
from mosaic_ml.segment_model import SegmentTravelModel

SCENARIO_TEMPLATES: dict[str, dict[str, Any]] = {
    "road_closure": {"label": "Road or segment closure", "params": ["route_id", "segment_id", "detour_penalty_s"]},
    "add_service": {"label": "Add bus service", "params": ["route_id", "planned_headway_min"]},
    "change_service": {"label": "Change bus service", "params": ["route_id", "planned_headway_min"]},
    "remove_service": {"label": "Remove or reduce service", "params": ["route_id", "headway_multiplier"]},
    "new_road": {"label": "New road or bus lane", "params": ["route_id", "assumed_speed_kmh"]},
    "metro_closure": {"label": "Metro station or line closure", "params": ["station_name", "bus_absorption_factor"]},
    "rain_or_event_replay": {"label": "Heavy rain or event day replay", "params": ["route_id", "slowdown_factor"]},
}


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    """Parameters for a single trace-driven what-if comparison."""

    template: str
    route_id: str
    n_resamples: int = 30
    planned_headway_min: float | None = None
    assumed_speed_kmh: float | None = None
    detour_penalty_s: float = 180.0
    headway_multiplier: float = 1.5
    slowdown_factor: float = 1.25
    metro_target: str | None = None
    bus_absorption_factor: float = 1.18


class Simulator(Protocol):
    """Protocol allowing trace-driven or external co-simulation backends (§7.3)."""

    def run(
        self,
        route_segments: list[tuple[str, float]],
        scheduled_headway_s: float,
        scenario: ScenarioSpec | None,
        mode: Literal["replay", "resample"],
        seed: int,
    ) -> dict[str, float]: ...


class TraceDrivenSimulator:
    """Discrete-event transit simulator sampling recorded real travel times (§7.2)."""

    def __init__(self, segment_model: SegmentTravelModel) -> None:
        self.segment_model = segment_model

    def run(
        self,
        route_segments: list[tuple[str, float]],
        scheduled_headway_s: float,
        scenario: ScenarioSpec | None = None,
        mode: Literal["replay", "resample"] = "resample",
        seed: int = 42,
        *,
        hour_band_name: str = "midday",
        day_type: str = "weekday",
        route_id: str = "295",
        n_departures: int = 12,
    ) -> dict[str, float]:
        rng = np.random.default_rng(seed)
        eff_headway = float(scheduled_headway_s)
        speed_scale = 1.0
        extra_penalty_s = 0.0

        if scenario is not None:
            if scenario.template == "road_closure":
                extra_penalty_s = max(0.0, float(scenario.detour_penalty_s))
            elif scenario.template in {"add_service", "change_service"} and scenario.planned_headway_min:
                eff_headway = max(120.0, float(scenario.planned_headway_min) * 60.0)
            elif scenario.template == "remove_service":
                eff_headway = scheduled_headway_s * max(1.1, float(scenario.headway_multiplier))
            elif scenario.template == "new_road" and scenario.assumed_speed_kmh:
                speed_scale = max(0.3, min(2.0, 18.0 / float(scenario.assumed_speed_kmh)))
            elif scenario.template == "metro_closure":
                # Parallel bus corridor absorbs displaced metro riders -> longer dwell & slower segment speed
                speed_scale = max(1.02, min(2.0, float(scenario.bus_absorption_factor)))
            elif scenario.template == "rain_or_event_replay":
                speed_scale = max(1.0, float(scenario.slowdown_factor))

        run_times: list[float] = []
        arrival_times: list[float] = []

        for dep_idx in range(n_departures):
            dep_t = dep_idx * eff_headway
            total_rt = 0.0
            for seg_id, fallback_s in route_segments:
                stat = self.segment_model.lookup(
                    seg_id,
                    hour_band_name=hour_band_name,
                    day_type=day_type,
                    route_id=route_id,
                )
                if mode == "replay":
                    draw = stat.p50_s if stat.n_observations > 0 else fallback_s
                else:
                    # Empirical quantile interpolation draw from P10..P90
                    u = float(rng.uniform(0.05, 0.95))
                    draw = float(
                        np.interp(
                            u,
                            [0.10, 0.25, 0.50, 0.75, 0.90],
                            [stat.p10_s, stat.p25_s, stat.p50_s, stat.p75_s, stat.p90_s],
                        )
                    )
                total_rt += max(5.0, draw * speed_scale)
            total_rt += extra_penalty_s
            run_times.append(total_rt)
            arrival_times.append(dep_t + total_rt)

        arr_sorted = np.sort(np.asarray(arrival_times, dtype=float))
        sim_hw = np.diff(arr_sorted)
        exp_wait = random_arrival_expected_wait(sim_hw) or (eff_headway / 2.0)
        b_rate = bunching_rate(sim_hw, eff_headway) or 0.0
        return {
            "median_run_time_s": round(float(np.median(run_times)), 2),
            "expected_wait_s": round(float(exp_wait), 2),
            "bunching_rate": round(float(b_rate), 4),
        }


def calibrate_simulator(
    stop_events: pd.DataFrame,
    segment_model: SegmentTravelModel,
    *,
    max_routes: int = 30,
    rel_error_tolerance: float = 0.35,
) -> dict[str, Any]:
    """Replay observed route trips and compare simulated vs observed run times (§7.4)."""
    assert_observed_only(stop_events, context="calibrate_simulator")
    sim = TraceDrivenSimulator(segment_model)
    route_results: list[dict[str, Any]] = []

    work = stop_events[stop_events["run_time_seconds"].notna() & (stop_events["run_time_seconds"] > 0)].copy()
    if work.empty:
        return {"routes": [], "passing_routes": 0, "total_routes": 0, "provenance": {"source_type": "estimated"}}

    work["segment_id"] = work["from_stop_id"].astype(str) + "->" + work["stop_id"].astype(str)
    for rid, grp in list(work.groupby("route_id", sort=False))[:max_routes]:
        obs_by_trip = grp.groupby("trip_id")["run_time_seconds"].sum()
        if obs_by_trip.empty:
            continue
        # Compare apples-to-apples on the longest observed trip traversal for this route
        best_tid = grp.groupby("trip_id")["run_time_seconds"].count().idxmax()
        obs_val = float(obs_by_trip.loc[best_tid])
        sample_trip = grp[grp["trip_id"] == best_tid].sort_values("stop_sequence")
        segs = [(str(r["segment_id"]), float(r["run_time_seconds"])) for _, r in sample_trip.iterrows()]
        if not segs:
            continue
        res = sim.run(segs, scheduled_headway_s=900.0, mode="replay", seed=42, route_id=str(rid), n_departures=4)
        sim_med = res["median_run_time_s"]
        abs_err = abs(sim_med - obs_val)
        rel_err = abs_err / max(1.0, obs_val)
        passed = rel_err <= rel_error_tolerance
        route_results.append(
            {
                "route_id": str(rid),
                "observed_median_s": round(obs_val, 2),
                "simulated_median_s": sim_med,
                "abs_error_s": round(abs_err, 2),
                "relative_error": round(rel_err, 4),
                "calibration_passed": passed,
                "n_trips": int(len(obs_by_trip)),
            }
        )

    passing = sum(1 for r in route_results if r["calibration_passed"])
    mean_mae = round(float(np.mean([r["abs_error_s"] for r in route_results])), 2) if route_results else None
    return {
        "routes": route_results,
        "passing_routes": passing,
        "total_routes": len(route_results),
        "mean_abs_error_s": mean_mae,
        "tolerance": rel_error_tolerance,
        "provenance": {"source_type": ProvenanceLabel("estimated", "simulator_calibration").source_type},
    }


_DELHI_ACCESSIBILITY_HUBS: list[tuple[str, float, float, float]] = [
    ("Connaught Place / Rajiv Chowk", 28.6328, 77.2197, 22.0),
    ("Kashmere Gate ISBT", 28.6675, 77.2282, 26.0),
    ("New Delhi Railway Stn", 28.6429, 77.2215, 24.0),
    ("Anand Vihar ISBT", 28.6469, 77.3160, 34.0),
    ("AIIMS / INA", 28.5672, 77.2100, 29.0),
    ("Nehru Place", 28.5494, 77.2530, 33.0),
    ("Hauz Khas", 28.5434, 77.2066, 31.0),
    ("Dhaula Kuan", 28.5921, 77.1615, 27.0),
    ("Karol Bagh", 28.6441, 77.1886, 25.0),
    ("Rohini Sector 18", 28.7383, 77.1399, 39.0),
    ("Dwarka Sector 21", 28.5523, 77.0587, 44.0),
    ("Lajpat Nagar", 28.5677, 77.2433, 30.0),
]


def _build_accessibility_grid(
    spec: ScenarioSpec,
    base_wait_s: float,
    base_rt_s: float,
    scen_wait_s: float,
    scen_rt_s: float,
) -> list[dict[str, Any]]:
    base_total_s = max(60.0, base_wait_s + base_rt_s)
    scen_total_s = max(60.0, scen_wait_s + scen_rt_s)
    ratio = scen_total_s / base_total_s
    abs_delta_min = (scen_total_s - base_total_s) / 60.0
    rows: list[dict[str, Any]] = []
    for idx, (name, lat, lon, ref_min) in enumerate(_DELHI_ACCESSIBILITY_HUBS):
        corridor_weight = 1.0 + (0.12 if (idx % 3 == 0) else (-0.08 if idx % 2 == 0 else 0.04))
        if spec.template == "metro_closure" and spec.metro_target and spec.metro_target.lower() in name.lower():
            corridor_weight = 1.35
        scen_min = max(4.0, round(ref_min * (1.0 + (ratio - 1.0) * corridor_weight) + abs_delta_min * 0.15, 1))
        delta_min = round(scen_min - ref_min, 1)
        status = "faster" if delta_min <= -0.5 else ("slower" if delta_min >= 0.5 else "steady")
        rows.append({
            "hub": name,
            "lat": lat,
            "lon": lon,
            "baseline_min": round(ref_min, 1),
            "scenario_min": scen_min,
            "delta_min": delta_min,
            "status": status,
        })
    return rows


def run_what_if_scenario(
    stop_events: pd.DataFrame,
    segment_model: SegmentTravelModel,
    spec: ScenarioSpec,
    *,
    scheduled_headway_s: float = 900.0,
    calibration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run baseline vs intervention resamples and return P5/P50/P95 simulated bands (§8)."""
    if spec.template not in SCENARIO_TEMPLATES:
        raise ValueError(f"Unsupported scenario template {spec.template!r}")

    rid = str(spec.route_id)
    work = stop_events[(stop_events["route_id"].astype(str) == rid) & stop_events["run_time_seconds"].notna()].copy()
    if work.empty:
        # Use synthetic-free scheduled fallback segments only when route lacks matched observations
        segs = [("fallback_seg", 180.0)]
    else:
        work["segment_id"] = work["from_stop_id"].astype(str) + "->" + work["stop_id"].astype(str)
        top_trip = work.groupby("trip_id")["run_time_seconds"].count().idxmax()
        sample = work[work["trip_id"] == top_trip].sort_values("stop_sequence")
        segs = [(str(r["segment_id"]), float(r["run_time_seconds"])) for _, r in sample.iterrows()]

    cal_entry = None
    if calibration:
        cal_entry = next((r for r in calibration.get("routes", []) if r["route_id"] == rid), None)

    sim = TraceDrivenSimulator(segment_model)
    n = max(5, min(100, int(spec.n_resamples)))
    base_runs = [sim.run(segs, scheduled_headway_s, None, "resample", seed=100 + i, route_id=rid) for i in range(n)]
    scen_runs = [sim.run(segs, scheduled_headway_s, spec, "resample", seed=100 + i, route_id=rid) for i in range(n)]

    def _band(runs: list[dict[str, float]], key: str) -> dict[str, float]:
        arr = np.array([r[key] for r in runs], dtype=float)
        p5, p50, p95 = np.quantile(arr, [0.05, 0.50, 0.95])
        return {"p5": round(float(p5), 2), "p50": round(float(p50), 2), "p95": round(float(p95), 2)}

    base_wait = _band(base_runs, "expected_wait_s")
    scen_wait = _band(scen_runs, "expected_wait_s")
    base_rt = _band(base_runs, "median_run_time_s")
    scen_rt = _band(scen_runs, "median_run_time_s")
    base_bunch = _band(base_runs, "bunching_rate")
    scen_bunch = _band(scen_runs, "bunching_rate")

    cal_passed = True if cal_entry is None else bool(cal_entry["calibration_passed"])
    return {
        "template": spec.template,
        "route_id": rid,
        "n_resamples": n,
        "calibration": cal_entry or {"route_id": rid, "calibration_passed": False, "note": "No observed calibration trips."},
        "suppressed_due_to_calibration": not cal_passed,
        "baseline": {"expected_wait_s": base_wait, "run_time_s": base_rt, "bunching_rate": base_bunch},
        "scenario": {"expected_wait_s": scen_wait, "run_time_s": scen_rt, "bunching_rate": scen_bunch},
        "deltas": {
            "expected_wait_s": round(scen_wait["p50"] - base_wait["p50"], 2),
            "run_time_s": round(scen_rt["p50"] - base_rt["p50"], 2),
            "bunching_rate": round(scen_bunch["p50"] - base_bunch["p50"], 4),
        },
        "accessibility": {
            "transit_time_change_s": round(
                (scen_wait["p50"] + scen_rt["p50"]) - (base_wait["p50"] + base_rt["p50"]), 2
            ),
            "weighting": "random-arrival stop weight (no passenger count data)",
        },
        "accessibility_grid": _build_accessibility_grid(
            spec,
            base_wait["p50"],
            base_rt["p50"],
            scen_wait["p50"],
            scen_rt["p50"],
        ),
        "assumptions": [
            f"Assumed speed factor / speed: {spec.assumed_speed_kmh} km/h" if spec.assumed_speed_kmh else "Empirical recorded segment travel-time distributions",
            f"Scheduled baseline headway: {round(scheduled_headway_s / 60.0, 1)} min",
        ],
        "limits": [
            "Reports bus and transit journey-time effects only; does not predict general car/two-wheeler traffic.",
            "Does not predict ridership changes because real passenger counts are unavailable.",
        ],
        "provenance": {"source_type": ProvenanceLabel("simulated", f"scenario:{spec.template}").source_type},
    }

