'use client';

import { useEffect, useState } from 'react';
import { CalibrationChart, ScenarioBandChart } from './charts';
import { Metric, Panel, Select, SourceTag, Tabs, Unavailable } from './parts';

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');

export { Reliability, Coverage, Models } from './evidence';

const templateMap: Record<string, { key: string; paramLabel: string; defaultVal: string; isMetro?: boolean; hint: string }> = {
  'Road closure': {
    key: 'road_closure',
    paramLabel: 'Extra detour delay (seconds)',
    defaultVal: '180',
    hint: 'Tests what happens to wait times and trip duration if a road segment closes and buses detour.',
  },
  'Add bus service': {
    key: 'add_service',
    paramLabel: 'New bus every (minutes)',
    defaultVal: '10',
    hint: 'Tests adding extra buses on a route so buses arrive more frequently.',
  },
  'Change bus schedule': {
    key: 'change_service',
    paramLabel: 'Updated bus every (minutes)',
    defaultVal: '12',
    hint: 'Tests changing how often buses run on an existing route.',
  },
  'Reduce bus service': {
    key: 'remove_service',
    paramLabel: 'Gap increase multiplier (e.g. 1.5 = 50% fewer buses)',
    defaultVal: '1.5',
    hint: 'Tests how much longer riders wait if fewer buses are running.',
  },
  'Dedicated bus lane / new road': {
    key: 'new_road',
    paramLabel: 'Expected bus speed (5 - 120 km/h)',
    defaultVal: '32',
    hint: 'Tests how much faster trips get if buses move on a dedicated lane or new road.',
  },
  'Metro closure': {
    key: 'metro_closure',
    paramLabel: 'Extra crowding slowdown on nearby buses (1.05 - 2.0)',
    defaultVal: '1.2',
    isMetro: true,
    hint: 'Tests how nearby bus routes slow down when Metro passengers shift onto buses.',
  },
  'Heavy rain or big event': {
    key: 'rain_or_event_replay',
    paramLabel: 'Traffic slowdown multiplier (1.0 - 3.0)',
    defaultVal: '1.25',
    hint: 'Tests how rain or a major city event slows down buses and increases bunching.',
  },
};

interface ScenarioOptions {
  bus_routes: Array<{ route_id: string; label: string; observed_trips: number }>;
  metro_lines: Array<{ id: string; label: string }>;
  metro_stations: Array<{ id: string; label: string }>;
}

interface ScenarioResult {
  template: string;
  route_id: string;
  metro_target?: string;
  n_resamples: number;
  suppressed_due_to_calibration: boolean;
  calibration: { relative_error?: number; calibration_passed?: boolean; note?: string };
  baseline: {
    expected_wait_s: { p5: number; p50: number; p95: number };
    run_time_s: { p5: number; p50: number; p95: number };
  };
  scenario: {
    expected_wait_s: { p5: number; p50: number; p95: number };
    run_time_s: { p5: number; p50: number; p95: number };
  };
  deltas: { expected_wait_s: number; run_time_s: number; bunching_rate: number };
  accessibility: { transit_time_change_s: number; weighting: string };
  accessibility_grid?: Array<{
    hub: string;
    lat: number;
    lon: number;
    baseline_min: number;
    scenario_min: number;
    delta_min: number;
    status: 'faster' | 'slower' | 'steady';
  }>;
  limits: string[];
}

export function ScenarioLab() {
  const [template, setTemplate] = useState('Road closure');
  const [tab, setTab] = useState('Configure');
  const [options, setOptions] = useState<ScenarioOptions>({ bus_routes: [], metro_lines: [], metro_stations: [] });
  const [routeId, setRouteId] = useState('295');
  const [metroTarget, setMetroTarget] = useState('');
  const [paramVal, setParamVal] = useState('180');
  const [resamples, setResamples] = useState('30');
  const [running, setRunning] = useState(false);
  const [jobMsg, setJobMsg] = useState<string | null>(null);
  const [result, setResult] = useState<ScenarioResult | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/scenarios/options`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d: ScenarioOptions | null) => {
        if (!d) return;
        setOptions(d);
        if (d.bus_routes.length) setRouteId(d.bus_routes[0].route_id);
        if (d.metro_lines.length) setMetroTarget(d.metro_lines[0].label);
      })
      .catch(() => undefined);
  }, []);

  function onTemplateChange(next: string) {
    setTemplate(next);
    setParamVal(templateMap[next].defaultVal);
    setJobMsg(null);
  }

  async function runScenario() {
    setRunning(true);
    setJobMsg('Starting simulation…');
    const info = templateMap[template];
    const num = Number(paramVal);
    const payload: Record<string, unknown> = {
      template: info.key,
      route_id: routeId.trim() || '295',
      metro_target: info.isMetro ? metroTarget : null,
      n_resamples: Math.max(5, Math.min(100, Number(resamples) || 30)),
    };
    if (info.key === 'road_closure') payload.detour_penalty_s = Math.max(0, Math.min(3600, Number.isFinite(num) ? num : 180));
    if (info.key === 'add_service' || info.key === 'change_service') payload.planned_headway_min = Math.max(2, Math.min(120, Number.isFinite(num) ? num : 10));
    if (info.key === 'remove_service') payload.headway_multiplier = Math.max(1.05, Math.min(4.0, Number.isFinite(num) ? num : 1.5));
    if (info.key === 'new_road') payload.assumed_speed_kmh = Math.max(5, Math.min(120, Number.isFinite(num) ? num : 32));
    if (info.key === 'metro_closure') payload.bus_absorption_factor = Math.max(1.02, Math.min(2.0, Number.isFinite(num) ? num : 1.2));
    if (info.key === 'rain_or_event_replay') payload.slowdown_factor = Math.max(1.0, Math.min(3.0, Number.isFinite(num) ? num : 1.25));

    try {
      const createRes = await fetch(`${API_BASE}/scenarios/v3`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!createRes.ok) {
        const err = await createRes.json().catch(() => ({}));
        setJobMsg(`Could not run simulation (${createRes.status}): ${JSON.stringify(err.detail || err)}`);
        setRunning(false);
        return;
      }
      const created = await createRes.json();
      const runRes = await fetch(`${API_BASE}/scenarios/v3/${created.id}/run`, { method: 'POST' });
      if (!runRes.ok) {
        setJobMsg(`Could not start simulation (${runRes.status}).`);
        setRunning(false);
        return;
      }
      const job = await runRes.json();
      for (let i = 0; i < 40; i++) {
        const jRes = await fetch(`${API_BASE}/jobs/${job.job_id}`);
        if (!jRes.ok) break;
        const j = await jRes.json();
        setJobMsg(`Running (${Math.round((j.progress || 0) * 100)}%)`);
        if (j.status === 'succeeded') {
          const res = await fetch(`${API_BASE}/scenarios/v3/${created.id}/results`).then((r) => r.json());
          setResult(res);
          setTab('Comparison');
          break;
        }
        if (j.status === 'failed') {
          setJobMsg(`Simulation failed: ${j.error || 'unknown error'}`);
          break;
        }
        await new Promise((r) => setTimeout(r, 250));
      }
    } catch {
      setJobMsg('Simulation service unavailable.');
    } finally {
      setRunning(false);
    }
  }

  const isMetro = Boolean(templateMap[template].isMetro);

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Test &ldquo;what-if&rdquo; changes—like closing a road or Metro line, adding
        buses, or heavy rain—using real recorded bus travel times from Delhi to see how wait times and trip times change.
      </p>
      <Tabs label="Scenario workspace" options={['Configure', 'Comparison', 'Accessibility']} value={tab} change={setTab} />
      <div className="v3-columns">
        <section className="v3-panel" hidden={tab !== 'Configure'}>
          <h2>Set up a test</h2>
          <Select label="What do you want to test?" options={Object.keys(templateMap)} value={template} change={onTemplateChange} />
          <p><small>{templateMap[template].hint}</small></p>

          {isMetro ? (
            <label>
              Metro line or station closed
              <select value={metroTarget} onChange={(e) => setMetroTarget(e.target.value)}>
                {options.metro_lines.map((m) => (
                  <option key={m.id} value={m.label}>{m.label}</option>
                ))}
                {options.metro_stations.map((s) => (
                  <option key={s.id} value={s.label}>Station: {s.label}</option>
                ))}
              </select>
            </label>
          ) : (
            <label>
              Delhi bus route to test
              {options.bus_routes.length ? (
                <select value={routeId} onChange={(e) => setRouteId(e.target.value)}>
                  {options.bus_routes.map((r) => (
                    <option key={r.route_id} value={r.route_id}>
                      {r.label} ({r.observed_trips} trips recorded)
                    </option>
                  ))}
                </select>
              ) : (
                <input value={routeId} onChange={(e) => setRouteId(e.target.value)} />
              )}
            </label>
          )}

          <label>
            {templateMap[template].paramLabel}
            <input type="number" step="any" value={paramVal} onChange={(e) => setParamVal(e.target.value)} />
          </label>
          <label>
            Simulation runs (5 - 100)
            <input value={resamples} min="5" max="100" type="number" onChange={(e) => setResamples(e.target.value)} />
          </label>
          <button className="v3-primary" type="button" disabled={running} onClick={runScenario}>
            {running ? 'Simulating…' : 'Run simulation'}
          </button>
          {jobMsg && <p role="status">{jobMsg}</p>}
        </section>

        {tab === 'Comparison' && (
          <Panel title="Before vs. after">
            <div className="chip-row">
              <SourceTag source="Simulated" />
              {result && (
                <small>
                  {result.metro_target ? `Closed Metro: ${result.metro_target} → nearby bus ${result.route_id} · ` : `Bus route ${result.route_id} · `}
                  {result.calibration.calibration_passed
                    ? 'Accuracy check passed'
                    : 'Early estimate (needs more days of bus history)'}
                </small>
              )}
            </div>
            {!result ? (
              <Unavailable>Choose a test and click &ldquo;Run simulation&rdquo; to compare normal vs. changed travel times.</Unavailable>
            ) : (
              <>
                {result.suppressed_due_to_calibration && (
                  <p className="offline-note">
                    Note: This route only has partial single-day recordings so far, so treat these numbers as an early estimate.
                  </p>
                )}
                <ScenarioBandChart
                  label="Average passenger wait time (seconds)"
                  baseline={result.baseline.expected_wait_s}
                  scenario={result.scenario.expected_wait_s}
                />
                <ScenarioBandChart
                  label="Total bus trip time (seconds)"
                  baseline={result.baseline.run_time_s}
                  scenario={result.scenario.run_time_s}
                />
                <Metric title="Change in wait time (seconds)" source="Simulated" value={result.deltas.expected_wait_s} />
                <Metric title="Change in trip time (seconds)" source="Simulated" value={result.deltas.run_time_s} />
              </>
            )}
          </Panel>
        )}

        {tab === 'Accessibility' && (
          <Panel title="City hub travel-time impact">
            <SourceTag source="Simulated" />
            {!result ? (
              <Unavailable>Run a simulation first to see how travel times change across key Delhi hubs.</Unavailable>
            ) : (
              <>
                <Metric
                  title="Typical route travel-time difference (seconds)"
                  source="Simulated"
                  value={result.accessibility.transit_time_change_s}
                />
                <p>Based on typical walk-up wait plus bus ride time across major Delhi hubs (no synthetic passenger counts used).</p>
                {result.accessibility_grid && result.accessibility_grid.length > 0 && (
                  <div className="hub-grid" aria-label="Delhi hub travel-time changes">
                    {result.accessibility_grid.map((row) => (
                      <div key={row.hub} className="hub-row">
                        <div>
                          <strong>{row.hub}</strong>
                          <div>
                            <small>
                              {row.baseline_min} min normally → {row.scenario_min} min in test
                            </small>
                          </div>
                        </div>
                        <span className={`delta-pill ${row.status}`}>
                          {row.delta_min > 0 ? `+${row.delta_min}` : row.delta_min} min
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </Panel>
        )}

        <Panel title="What this tells you (and limits)">
          <p>
            Compares normal bus service against your chosen change over {result?.n_resamples ?? 30} simulated runs using real recorded travel times.
          </p>
          <details open>
            <summary>Good to know</summary>
            <p>Shows effects on buses and transit trips only—does not model private cars or two-wheelers.</p>
            <p>Does not guess how many new riders might switch modes because live passenger counts are unavailable.</p>
          </details>
        </Panel>
      </div>
    </>
  );
}

export function Advisory() {
  const [routeId, setRouteId] = useState('295');
  const [stopId, setStopId] = useState('control_stop');
  const [gap, setGap] = useState('');
  const [advice, setAdvice] = useState<Record<string, unknown> | null>(null);
  const [policies, setPolicies] = useState<Record<string, unknown> | null>(null);

  async function fetchAdvice() {
    const qs = new URLSearchParams({ route_id: routeId.trim() || '295', stop_id: stopId.trim() || 'control_stop' });
    if (gap.trim()) qs.set('leader_gap_s', gap.trim());
    const [advRes, polRes] = await Promise.all([
      fetch(`${API_BASE}/advisory?${qs}`).then((r) => (r.ok ? r.json() : null)),
      fetch(`${API_BASE}/policies`).then((r) => (r.ok ? r.json() : null)),
    ]);
    if (advRes) setAdvice(advRes);
    if (polRes) setPolicies(polRes);
  }

  useEffect(() => {
    void fetchAdvice();
  }, []);

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Helps dispatchers prevent buses from bunching together by advising whether
        a bus should pause briefly at a stop or keep going. Drivers and dispatchers always make the final call.
      </p>
      <div className="v3-columns">
        <Panel title="Bus &amp; stop check">
          <label>
            Bus route number
            <input value={routeId} onChange={(e) => setRouteId(e.target.value)} />
          </label>
          <label>
            Stop ID
            <input value={stopId} onChange={(e) => setStopId(e.target.value)} />
          </label>
          <label>
            Time behind bus ahead (seconds, optional)
            <input type="number" placeholder="Uses latest live bus gap if empty" value={gap} onChange={(e) => setGap(e.target.value)} />
          </label>
          <button className="v3-primary" type="button" onClick={fetchAdvice}>
            Get advice
          </button>
          <Metric
            title="Usual stop dwell time (seconds)"
            source="Estimated"
            value={advice?.historical_dwell_s as number | undefined}
          />
        </Panel>
        <Panel title="Suggested action">
          {advice ? (
            <>
              <div className="chip-row">
                <SourceTag source={advice.hold_seconds ? 'Predicted' : 'Estimated'} />
                <strong>{String(advice.action)}</strong>
              </div>
              <p>{String(advice.reason)}</p>
              <p>
                <strong>{String(advice.disclaimer)}</strong>
              </p>
            </>
          ) : (
            <Unavailable>Enter a route to check bus spacing and hold advice.</Unavailable>
          )}
          <details open>
            <summary>Safety rules</summary>
            <p>Never advises holding for more than 90 seconds, and never holds a bus where a safety alert is active.</p>
            {policies && <p>Active rule: <strong>{String(policies.shipped_policy)}</strong> — {String(policies.reason || '')}</p>}
          </details>
        </Panel>
      </div>
    </>
  );
}

export function Evaluation() {
  const [baseline, setBaseline] = useState('Historical median');
  const [data, setData] = useState<{
    preliminary: boolean;
    replay: {
      evaluated_journeys: number;
      excluded_journeys: number;
      baselines?: { timetable_mae_s: number; historical_median_mae_s: number; mosaic_mae_s: number };
      interval_coverage_80pct?: number;
      transfer_success_rate_at_p90?: number;
      probability_calibration?: Array<{ predicted_probability: number; observed_success_rate: number; n_samples: number }>;
    };
    policies: { shipped_policy: string; reason?: string };
    drift: { status: string; ratio?: number };
  } | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/evaluation/summary`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setData(d);
      })
      .catch(() => undefined);
  }, []);

  const b = data?.replay?.baselines;

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Tests how accurate MOSAIC’s trip predictions really were by replaying past
        Delhi bus trips and comparing them against the published timetable and typical past travel times.
      </p>
      <div className="v3-columns">
        <Panel title="Past trip accuracy check">
          <Tabs label="Compare against" options={['Historical median', 'Timetable']} value={baseline} change={setBaseline} />
          {data?.preliminary && <small>Early check based on today’s collected bus trips</small>}
          <Metric
            title={baseline === 'Timetable' ? 'Published timetable average error (seconds)' : 'Typical past-time average error (seconds)'}
            source="Estimated"
            value={baseline === 'Timetable' ? b?.timetable_mae_s : b?.historical_median_mae_s}
          />
          <Metric title="MOSAIC prediction average error (seconds)" source="Estimated" value={b?.mosaic_mae_s} />
          <Metric
            title="Trips arriving within our predicted window"
            source="Estimated"
            value={data?.replay?.interval_coverage_80pct != null ? `${(data.replay.interval_coverage_80pct * 100).toFixed(1)}%` : null}
          />
          <Metric
            title="Trips arriving before our latest estimate"
            source="Estimated"
            value={data?.replay?.transfer_success_rate_at_p90 != null ? `${(data.replay.transfer_success_rate_at_p90 * 100).toFixed(1)}%` : null}
          />
        </Panel>
        <Panel title="Confidence accuracy">
          <CalibrationChart bins={data?.replay?.probability_calibration || []} />
        </Panel>
        <Panel title="Check summary">
          <Metric title="Past trips checked" source="Observed" value={data?.replay?.evaluated_journeys} />
          <Metric title="Skipped trips (too few GPS points)" source="Observed" value={data?.replay?.excluded_journeys} />
          <Metric title="Model health check" source="Estimated" value={data?.drift?.status === 'stable' ? 'Healthy' : data?.drift?.status} />
          <details open>
            <summary>Bus holding check</summary>
            <p>
              {data?.policies?.reason ||
                'Compares holding buses briefly against running without holds on past trips.'}
            </p>
          </details>
        </Panel>
      </div>
    </>
  );
}
