'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { UncertaintyBar } from './charts';
import { Panel, Metric, SourceTag, Unavailable } from './parts';
import { useEvidence, statusSchema, registrySchema, reliabilitySchema, anomalySchema, modelHistorySchema } from './evidence-api';

const EVIDENCE_API = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');

function RequestState({ failed, hasData, retry }: { failed: boolean; hasData: boolean; retry: () => void }) {
  if (failed) return <div role="status"><Unavailable>{hasData ? 'Could not refresh — showing the last available data.' : 'This section is not available right now. Please try again shortly.'}</Unavailable><button className="v3-secondary" onClick={retry}>Try again</button></div>;
  return hasData ? null : <p role="status">Loading live records…</p>;
}

export function Coverage() {
  const { data, failed, retry } = useEvidence('/data/status', statusSchema);
  const poll = data?.collector?.last_successful_poll_utc;
  const stale = poll && Date.now() - Date.parse(poll) > 120000;
  const matching = data?.matching;
  return <>
    <p className="page-intro">
      <strong>What this page does:</strong> Shows whether the live Delhi bus feed is connected, how many days of real
      bus history have been saved so far, and how many bus trips matched the city schedule.
    </p>
    <RequestState failed={failed} hasData={!!data} retry={retry} />
    {data && <div className="v3-columns">
      <Panel title="Live feed health">
        <p>{stale ? 'Live feed has not updated recently.' : data.collector?.status === 'healthy' ? 'Connected and archiving every 30 seconds' : (data.collector?.status ?? 'Waiting for feed')}</p>
        <Metric title="Last update (Delhi time)" source="Observed" value={poll && new Date(poll).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} />
        <Metric title="Buses tracked right now" source="Observed" value={data.collector?.unique_vehicles_last_poll} />
        <Metric title="Active bus routes right now" source="Observed" value={data.collector?.unique_routes_last_poll} />
        <Metric title="Days of history saved" source="Observed" value={data.days_archived.length} />
      </Panel>
      <Panel title="Schedule matching">
        <Metric title="Trips matched to stops" source="Estimated" value={matching?.matched_trips} />
        <Metric title="Approximate matches (route + time)" source="Estimated" value={matching?.low_confidence_trips} />
        <Metric title="Skipped trips (too few GPS pings)" source="Estimated" value={matching?.discarded_trips} />
        <details><summary>Why some trips were skipped</summary>{matching?.discard_reasons && Object.keys(matching.discard_reasons).length ?
          Object.entries(matching.discard_reasons).map(([reason, value]) => <Metric key={reason} title={reason.replaceAll('_', ' ')} value={value} source="Estimated" />) : <p>No breakdown available.</p>}</details>
      </Panel>
    </div>}
    <div className="v3-columns"><Panel title="Data sources &amp; credits"><p>Live Delhi bus positions come from Delhi Open Transit Data (OTD). Published timetables are approximate estimates.</p><a className="text-link" href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a></Panel>
      <Panel title="Simulation accuracy"><Unavailable>See Scenario lab for per-route simulation accuracy checks.</Unavailable></Panel></div>
  </>;
}

export function Models() {
  const { data, failed, retry } = useEvidence('/models', registrySchema);
  const hist = useEvidence('/models/history', modelHistorySchema);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const registry = data?.summary;
  const arrival = registry?.models.model_a_arrival;
  const segments = registry?.models.model_b_segment_stats;
  const signals = registry?.models.model_c_anomaly;

  async function runModelAction(endpoint: '/models/retrain' | '/models/rollback' | '/models/auto-schedule', payload?: unknown) {
    setActionBusy(true);
    setActionMsg(null);
    try {
      const res = await fetch(EVIDENCE_API + endpoint, {
        method: 'POST',
        headers: payload ? { 'Content-Type': 'application/json' } : undefined,
        body: payload ? JSON.stringify(payload) : undefined,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setActionMsg(body.detail || 'Could not complete update.');
      } else {
        setActionMsg(body.reason || (body.enabled != null ? `Automatic 02:00 IST retraining ${body.enabled ? 'enabled' : 'disabled'}.` : 'Model check completed.'));
        retry();
        hist.retry();
      }
    } catch {
      setActionMsg('Model update service unavailable.');
    } finally {
      setActionBusy(false);
    }
  }

  return <>
    <p className="page-intro">
      <strong>What this page does:</strong> Shows how accurate MOSAIC’s prediction models are compared against simple
      averages and the published timetable, using only later trips they never trained on.
    </p>
    <RequestState failed={failed} hasData={!!data} retry={retry} />
    {data && !registry && <Unavailable>No trained model summary found yet.</Unavailable>}
    {registry && <div className="v3-columns">
      <Panel title="Training history"><p>{registry.preliminary ? 'Early version (still gathering more days)' : 'Trained model'} · {registry.version}</p>
        <Metric title="Days of real data used" value={registry.service_days} source="Observed" />
        <Link className="text-link" href="/evaluation">See past trip replay check</Link>
      </Panel>
      <Panel title="Bus arrival predictions">
        {([['Published timetable', arrival?.timetable], ['Typical past travel time', arrival?.historical_median], ['MOSAIC prediction model', arrival?.xgboost]] as const).map(([name, errors]) =>
          <div key={name}><Metric title={name + ' · average error (seconds)'} value={errors?.mae_s?.toFixed(1)} source="Estimated" />
            <Metric title={name + ' · error spread (seconds)'} value={errors?.rmse_s?.toFixed(1)} source="Estimated" /></div>)}
        <Metric title="Trips arriving inside expected range" value={arrival?.interval_coverage_80pct == null ? null : (arrival.interval_coverage_80pct * 100).toFixed(1) + '%'} source="Estimated" />
      </Panel>
      <Panel title="Road segment database"><Metric title="Road segments measured" value={segments?.segments} source="Estimated" /><Metric title="Bus routes covered" value={segments?.routes_covered} source="Estimated" /></Panel>
      <Panel title="Delay detector"><Metric title="Bus trips checked" value={signals?.total_rows} source="Observed" /><Metric title="Possible delays flagged" value={signals?.flagged_rows} source="Predicted" /><p>Our system flags buses that look unusually slow or stopped. A person reviews and confirms each one.</p></Panel>
      <Panel title="Automatic updates &amp; rollback">
        <p><small>Storage: {hist.data?.postgis_configured ? 'PostgreSQL + PostGIS' : 'Local SQLite'} · Active version: {hist.data?.active?.version ?? registry.version}</small></p>
        <label className="step-free-toggle">
          <input
            type="checkbox"
            checked={Boolean(hist.data?.auto_retrain?.enabled)}
            disabled={actionBusy}
            onChange={(e) => void runModelAction('/models/auto-schedule', { enabled: e.target.checked })}
          />
          Auto-retrain daily at {hist.data?.auto_retrain?.schedule_ist ?? '02:00'} IST
        </label>
        <div className="chip-row">
          <button type="button" className="v3-primary" disabled={actionBusy} onClick={() => void runModelAction('/models/retrain')}>
            {actionBusy ? 'Checking…' : 'Check & retrain model'}
          </button>
          {hist.data?.active?.previous_version && (
            <button type="button" className="v3-secondary" disabled={actionBusy} onClick={() => void runModelAction('/models/rollback')}>
              Restore previous version
            </button>
          )}
        </div>
        {actionMsg && <p role="status">{actionMsg}</p>}
        {hist.data?.items?.length ? hist.data.items.slice(0, 4).map((entry, idx) => (
          <div key={entry.timestamp_utc + '-' + idx} className="lineage-step">
            <strong>{entry.action === 'rollback' ? 'Restored model' : entry.promoted ? 'Updated active model' : 'Kept current model'}</strong>{' '}
            <SourceTag source={entry.promoted ? 'Predicted' : 'Observed'} />
            <p>{entry.reason}</p>
            <time>{new Date(entry.timestamp_utc).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })}</time>
          </div>
        )) : <p>No automated update checks recorded yet. Click above to test new live recordings against the active model.</p>}
      </Panel>
    </div>}
  </>;
}

function RouteEvidence({ route }: { route: string }) {
  const { data, failed, retry } = useEvidence('/routes/' + encodeURIComponent(route) + '/reliability', reliabilitySchema);
  return <><RequestState failed={failed} hasData={!!data} retry={retry} />
    {data && <>
      <Metric title="Recorded stop arrivals" source="Observed" value={data.matched_stop_events} />
      <Metric title="Bus spacing observations" source="Observed" value={data.headway_observations} />
      <Metric title="Bus spacing consistency (lower = steadier)" source="Estimated" value={data.headway_cv} />
      <Metric title="Buses arriving back-to-back (bunching)" source="Estimated" value={data.bunching_rate != null ? `${(data.bunching_rate * 100).toFixed(1)}%` : null} />
      <Metric title="Scheduled gap between buses (seconds)" source="Scheduled" value={data.scheduled_headway_s} />
      <Metric title="Typical wait if you walk up (seconds)" source="Estimated" value={data.expected_random_wait_s} />
      {data.run_time_spread && data.run_time_spread.p10_s != null && data.run_time_spread.p50_s != null && data.run_time_spread.p90_s != null && (
        <UncertaintyBar
          p10={data.run_time_spread.p10_s}
          p50={data.run_time_spread.p50_s}
          p90={data.run_time_spread.p90_s}
          maxScale={Math.max(120, data.run_time_spread.p90_s * 1.1)}
          unit="s"
        />
      )}
      <p>Gap source: {data.scheduled_headway_source === 'route_trips' ? 'route timetable' : 'default estimate'}.</p>
    </>}
  </>;
}

export function Reliability() {
  const [draft, setDraft] = useState('295');
  const [route, setRoute] = useState('295');
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get('route')?.trim();
    if (q) {
      setDraft(q);
      setRoute(q);
    }
  }, []);
  const { data, failed, retry } = useEvidence('/anomalies?limit=10', anomalySchema);
  return <>
    <p className="page-intro">
      <strong>What this page does:</strong> Check how consistent any Delhi bus route is—whether buses arrive evenly or
      bunch up together—and review recent unusual slowdowns detected across the city.
    </p>
    <div className="v3-columns"><Panel title="Check a bus route">
      <form onSubmit={event => { event.preventDefault(); setRoute(draft.trim()); }}>
        <label>Bus route ID (e.g. 295, 354, 2232)<input value={draft} onChange={event => setDraft(event.target.value)} required maxLength={100} /></label>
        <button className="v3-primary" disabled={!draft.trim()}>Inspect route</button>
      </form>
      {route && <RouteEvidence key={route} route={route} />}
    </Panel><Panel title="Recent slowdown warnings">
        <RequestState failed={failed} hasData={!!data} retry={retry} />
        {data && <>{data.preliminary && <p><small>Early detector (based on today’s live bus data)</small></p>}
          {data.items.length ? <><p>These buses were moving unusually slowly or weren't updating — our system flagged them as possible delays.</p>
            {data.items.map((item, i) => <div className="lineage-step" key={item.entity_id + '-' + i}><strong>Bus {item.entity_id}</strong> <SourceTag source="Predicted" />
              <p>{item.triggered_rules.map(rule => rule.replaceAll(/_/g, ' ')).join(', ') || 'Moving slower than usual'}</p>
              <time>{new Date(item.observed_at).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' })}</time> <SourceTag source="Observed" /></div>)}</> :
            <p>No unusual slowdowns detected right now.</p>}</>}
      </Panel></div>
  </>;
}
