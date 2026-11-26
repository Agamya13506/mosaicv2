'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowRight, ArrowUpDown, ArrowUpRight, Route, Sparkles } from 'lucide-react';
import { UncertaintyBar } from './charts';
import { DelhiAtlas } from './map-canvas';
import { Metric, Panel, SourceTag, Tabs, Unavailable } from './parts';
import { useJourney } from './shell';

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');

interface ForecastRouteItem {
  route_id: string;
  route_name?: string;
  predicted_segment_s: number;
  p10_s: number;
  p90_s: number;
  historical_median_s: number;
  slowdown_ratio: number;
  model_used: string;
}

interface StopCandidate {
  stop_id: string;
  stop_name: string;
  lat: number;
  lon: number;
  mode: string;
  kind?: string;
}

interface PlanLeg {
  mode: string;
  route_id: string;
  route_name: string;
  from_stop_name: string;
  to_stop_name: string;
  stops_count: number;
  coordinates?: [number, number][];
  stops?: Array<{ stop_id: string; stop_name: string; lat: number; lon: number }>;
  step_free_lifts?: boolean | null;
  accessibility_note?: string | null;
  p10_s: number;
  p50_s: number;
  p90_s: number;
  live_data: boolean;
  scheduled_only: boolean;
  source_type: string;
}

interface PlannedItinerary {
  id: string;
  legs: PlanLeg[];
  transfers: number;
  walk_m: number;
  p10_s: number;
  p50_s: number;
  p90_s: number;
  overall_success_prob: number;
  why_ranked: string;
  assumptions: string[];
}

interface AlertItem {
  id: string;
  alert_type: string;
  entity_id: string;
  title: string;
  notice_text: string;
  verification: string;
  confidence?: number;
  status: string;
  source_type: string;
}

export function LiveMap() {
  const [horizon, setHorizon] = useState('30 min');
  const [layers, setLayers] = useState(['Routes', 'Stops', 'Vehicles', 'Alerts']);
  const [forecasts, setForecasts] = useState<ForecastRouteItem[]>([]);
  const [fcNote, setFcNote] = useState<string | null>(null);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);

  const horizonNum = horizon.startsWith('15') ? 15 : horizon.startsWith('60') ? 60 : 30;

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(`${API_BASE}/forecast/routes?horizon=${horizonNum}&limit=4`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.items) {
          setForecasts(d.items);
          setFcNote(d.preliminary ? 'Early forecast (collecting more days of history)' : null);
        }
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [horizonNum]);

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(`${API_BASE}/alerts?status=active`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.items) setAlerts(d.items.slice(0, 4));
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, []);

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Explore live Delhi buses, Metro lines, bus stops, and any active road or
        station closures on one map. Click any bus dot, station, or alert pin to inspect it or start planning a trip.
      </p>
      <DelhiAtlas
        layers={layers}
        onToggleLayer={(layer) =>
          setLayers((old) => (old.includes(layer) ? old.filter((x) => x !== layer) : [...old, layer]))
        }
      />
      <div className="v3-columns">
        <Panel title="Expected travel times ahead">
          <Tabs label="Forecast window" options={['15 min', '30 min', '60 min']} value={horizon} change={setHorizon} />
          {forecasts.length ? (
            <>
              {fcNote && <small>{fcNote}</small>}
              {forecasts.map((item) => (
                <Metric
                  key={item.route_id}
                  title={`Bus ${item.route_name || item.route_id} · usual ${Math.round(item.historical_median_s)}s per stop`}
                  source="Predicted"
                  value={`${Math.round(item.predicted_segment_s)}s (${item.slowdown_ratio.toFixed(2)}×)`}
                />
              ))}
            </>
          ) : (
            <>
              <Metric title="Expected slowdown compared to usual" source="Predicted" />
              <Unavailable>Forecasts will appear once the prediction service is running.</Unavailable>
            </>
          )}
        </Panel>
        <Panel title="Active closures & delays">
          <div className="chip-row">
            <SourceTag source="Observed" />
            <SourceTag source="Predicted" />
          </div>
          {alerts.length ? (
            alerts.map((a) => (
              <div className="lineage-step" key={a.id}>
                <strong>{a.title}</strong> <small>({a.verification === 'inferred' ? 'possible slowdown' : 'confirmed'})</small>
                <p>{a.notice_text}</p>
              </div>
            ))
          ) : (
            <p>No active closures or unusual delays reported right now.</p>
          )}
          <Link className="text-link" href="/alerts">
            See all alerts <ArrowUpRight size={15} />
          </Link>
        </Panel>
      </div>
    </>
  );
}

function StopAutocomplete({
  label,
  value,
  placeholder,
  onSelect,
}: {
  label: string;
  value: string;
  placeholder: string;
  onSelect: (name: string, id: string, latlon: [number, number] | null) => void;
}) {
  const [matches, setMatches] = useState<StopCandidate[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const q = value.trim();
    if (!open || q.length < 2) {
      setMatches([]);
      return;
    }
    const ctrl = new AbortController();
    fetch(`${API_BASE}/stops/search?q=${encodeURIComponent(q)}&limit=8`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.items) setMatches(d.items);
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [value, open]);

  return (
    <div className="autocomplete-wrap">
      <label>
        {label}
        <input
          autoComplete="off"
          placeholder={placeholder}
          value={value}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setOpen(true);
            onSelect(e.target.value, '', null);
          }}
        />
      </label>
      {open && matches.length > 0 && (
        <ul className="suggest-list" role="listbox" aria-label={`${label} suggestions`}>
          {matches.map((m) => (
            <li key={`${m.mode}:${m.stop_id}`}>
              <button
                type="button"
                onClick={() => {
                  const isPlace = m.mode === 'place';
                  onSelect(
                    m.stop_name,
                    isPlace ? '' : `${m.mode}:${m.stop_id}`,
                    [m.lat, m.lon]
                  );
                  setOpen(false);
                  setMatches([]);
                }}
              >
                <span>{m.stop_name}</span>
                <small>{m.mode === 'place' ? 'area / landmark' : m.mode}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Planner() {
  const router = useRouter();
  const { draft, update } = useJourney();
  const [stepFree, setStepFree] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const [itineraries, setItineraries] = useState<PlannedItinerary[]>([]);
  const [removed, setRemoved] = useState<Array<{ route_id: string; reason: string }>>([]);
  const [activeClosures, setActiveClosures] = useState<Array<{ title: string; alert_type: string; notice_text: string }>>([]);

  async function findJourneys() {
    setLoading(true);
    setError(null);
    setSearched(true);
    try {
      let fromId = draft.fromId;
      let toId = draft.toId;
      let fromLL = draft.fromLatLon;
      let toLL = draft.toLatLon;

      if (!fromId && !fromLL && draft.from.trim()) {
        const res = await fetch(`${API_BASE}/stops/search?q=${encodeURIComponent(draft.from.trim())}&limit=1`);
        const data = await res.json();
        const hit = data.items?.[0];
        if (hit) {
          fromLL = [hit.lat, hit.lon];
          if (hit.mode !== 'place') fromId = `${hit.mode}:${hit.stop_id}`;
        }
      }
      if (!toId && !toLL && draft.to.trim()) {
        const res = await fetch(`${API_BASE}/stops/search?q=${encodeURIComponent(draft.to.trim())}&limit=1`);
        const data = await res.json();
        const hit = data.items?.[0];
        if (hit) {
          toLL = [hit.lat, hit.lon];
          if (hit.mode !== 'place') toId = `${hit.mode}:${hit.stop_id}`;
        }
      }

      const res = await fetch(`${API_BASE}/plan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin_stop_id: fromId || null,
          dest_stop_id: toId || null,
          origin_latlon: fromLL,
          dest_latlon: toLL,
          depart_at: draft.departure || null,
          preset: draft.preset,
          step_free: stepFree,
        }),
      });
      if (!res.ok) throw new Error('Planning request failed');
      const data = await res.json();
      const found: PlannedItinerary[] = data.itineraries || [];
      setItineraries(found);
      setRemoved(data.removed_due_to_closures || []);
      setActiveClosures(data.active_closures || []);
      if (!found.length) {
        setError(data.message || 'No direct or up to 2-transfer bus/Metro route was found between those two places. Try picking a nearby main road or Metro station.');
      }
      if (found[0]) update({ selectedPlan: found[0] });
    } catch {
      setError('Could not reach the trip planner right now. Make sure the API server is running.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Type any Delhi area, landmark, Metro station, or bus stop to find bus and
        Metro trips. Each option shows how long it typically takes, the earliest/latest likely arrival, and whether your
        transfers are safe.
      </p>
      <div className="v3-columns">
        <Panel title="Where are you going?">
          <div className="journey-fields">
            <StopAutocomplete
              label="Starting from (area, landmark, or stop)"
              value={draft.from}
              placeholder="Connaught Place, Delhi Cantt, AIIMS..."
              onSelect={(from, fromId, fromLatLon) => update({ from, fromId, fromLatLon })}
            />
            <button
              className="swap"
              type="button"
              aria-label="Swap start and destination"
              onClick={() =>
                update({
                  from: draft.to,
                  to: draft.from,
                  fromId: draft.toId,
                  toId: draft.fromId,
                  fromLatLon: draft.toLatLon,
                  toLatLon: draft.fromLatLon,
                })
              }
            >
              <ArrowUpDown size={18} />
            </button>
            <StopAutocomplete
              label="Going to (area, landmark, or stop)"
              value={draft.to}
              placeholder="Nehru Place, Pratap Nagar, Hauz Khas..."
              onSelect={(to, toId, toLatLon) => update({ to, toId, toLatLon })}
            />
          </div>
          <label>
            When are you leaving?
            <input
              type="datetime-local"
              value={draft.departure}
              onChange={(e) => update({ departure: e.target.value })}
            />
          </label>
          <Tabs
            label="What matters most"
            options={['Fastest', 'Most reliable', 'Least walking']}
            value={draft.preset}
            change={(preset) => update({ preset })}
          />
          <label className="step-free-toggle">
            <input type="checkbox" checked={stepFree} onChange={(e) => setStepFree(e.target.checked)} />
            Prefer step-free Metro stations with lifts
          </label>
          <button
            className="v3-primary"
            type="button"
            disabled={loading || !draft.from.trim() || !draft.to.trim()}
            onClick={findJourneys}
          >
            {loading ? 'Finding routes…' : 'Find journeys'} <ArrowRight size={15} />
          </button>
          {error && <Unavailable>{error}</Unavailable>}
          {activeClosures.length > 0 && (
            <details open>
              <summary>Active closures affecting the network ({activeClosures.length})</summary>
              {activeClosures.map((c, i) => (
                <p key={i}>
                  <strong>{c.title}:</strong> {c.notice_text}
                </p>
              ))}
            </details>
          )}
          {removed.length > 0 && (
            <details open>
              <summary>Skipped due to closures ({removed.length})</summary>
              {removed.map((r, i) => (
                <p key={i}>
                  <strong>{r.route_id}:</strong> {r.reason}
                </p>
              ))}
            </details>
          )}
        </Panel>

        <Panel title="Suggested journeys">
          {itineraries.length === 0 ? (
            <>
              <Route className="panel-icon" />
              <p>
                {searched
                  ? 'No bus or Metro routes matched those two spots with 0 or 1 transfer. Try picking a suggested place from the dropdown.'
                  : 'Pick your starting point and destination to compare bus and Metro options with realistic arrival times.'}
              </p>
            </>
          ) : (
            <div className="capsule-list">
              {itineraries.map((it, idx) => (
                <div key={it.id} className={idx === 0 ? 'capsule-row best' : 'capsule-row'}>
                  <div className="chip-row">
                    {idx === 0 && (
                      <span className="best-badge">
                        <Sparkles size={13} /> Best match
                      </span>
                    )}
                    <strong>
                      {it.legs.map((l) => (l.mode === 'walk' ? `Walk ${l.route_name}` : `${l.mode === 'metro' ? 'Metro' : 'Bus'} ${l.route_name}`)).join(' → ')}
                    </strong>
                    <SourceTag source={it.legs.some((l) => l.live_data) ? 'Predicted' : 'Scheduled'} />
                  </div>
                  <UncertaintyBar
                    p10={it.p10_s / 60}
                    p50={it.p50_s / 60}
                    p90={it.p90_s / 60}
                    maxScale={Math.max(30, it.p90_s / 60)}
                    unit="min"
                  />
                  <div className="chip-row">
                    <small>
                      {it.transfers === 0 ? 'Direct' : `${it.transfers} change`} · {Math.round(it.walk_m)} m walk ·{' '}
                      {Math.round(it.overall_success_prob * 100)}% chance of catching connections
                      {it.legs.some((l) => l.step_free_lifts) ? ' · Lifts available' : ''}
                    </small>
                    <button
                      className="v3-secondary"
                      type="button"
                      onClick={() => {
                        update({ selectedPlan: it });
                        router.push('/map');
                      }}
                    >
                      Show on map
                    </button>
                    <button
                      className="v3-secondary"
                      type="button"
                      onClick={() => {
                        update({ selectedPlan: it });
                        router.push('/itinerary');
                      }}
                    >
                      Step-by-step <ArrowRight size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}

export function Itinerary() {
  const { draft } = useJourney();
  const plan = draft.selectedPlan as PlannedItinerary | null;

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Shows step-by-step details for your chosen trip, including realistic bus
        arrival windows, schedule-based Metro timings, and how safe each transfer is.
      </p>
      <Link className="text-link" href="/plan">
        ← Back to trip planner
      </Link>
      <div className="v3-columns">
        <Panel title="Trip steps">
          {!plan ? (
            <>
              <Unavailable>Choose a journey in the trip planner first to see every bus and Metro leg.</Unavailable>
              <Metric title="Bus arrival window" source="Predicted" />
              <Metric title="Metro arrival time" source="Scheduled" />
              <Metric title="Chance of making connections" source="Estimated" />
            </>
          ) : (
            <>
              {plan.legs.map((leg, i) => (
                <div key={i} className="leg-item">
                  <div className="chip-row">
                    <strong>
                      Step {i + 1}: {leg.mode === 'walk' ? 'Walk' : leg.mode === 'metro' ? 'Metro' : 'Bus'} {leg.route_name}
                    </strong>
                    <SourceTag source={leg.live_data ? 'Predicted' : leg.mode === 'walk' ? 'Estimated' : 'Scheduled'} />
                    {leg.scheduled_only && leg.mode !== 'walk' && <small>Timetable only</small>}
                  </div>
                  <p>
                    {leg.from_stop_name} → {leg.to_stop_name}
                    {leg.stops_count ? ` (${leg.stops_count} stops)` : ''}
                    {leg.accessibility_note && (
                      <>
                        <br />
                        <small>{leg.accessibility_note}</small>
                      </>
                    )}
                  </p>
                  <UncertaintyBar
                    p10={leg.p10_s / 60}
                    p50={leg.p50_s / 60}
                    p90={leg.p90_s / 60}
                    maxScale={Math.max(20, leg.p90_s / 60)}
                    unit="min"
                  />
                </div>
              ))}
              <Metric
                title="Chance of making all connections"
                source="Estimated"
                value={`${Math.round(plan.overall_success_prob * 100)}%`}
              />
              <Link className="v3-secondary" href="/map">
                Draw this journey on the live map <ArrowRight size={14} />
              </Link>
            </>
          )}
        </Panel>
        <Panel title="Why we picked this option">
          <p>
            Priority chosen: <strong>{draft.preset}</strong>
          </p>
          {plan && <p>{plan.why_ranked}</p>}
          <details open>
            <summary>Notes &amp; assumptions</summary>
            <p>Metro trains follow published timetables (live Metro positions are not available).</p>
            <p>Bus routes without recent GPS matches also fall back to the published timetable.</p>
            <p>Connection chances assume each leg’s delay is independent of the previous leg.</p>
          </details>
        </Panel>
      </div>
    </>
  );
}

export function Alerts() {
  const [period, setPeriod] = useState('Active');
  const [items, setItems] = useState<AlertItem[]>([]);
  const [sourceUrl, setSourceUrl] = useState('');
  const [noticeTime, setNoticeTime] = useState('');
  const [entityId, setEntityId] = useState('');
  const [title, setTitle] = useState('');
  const [noticeText, setNoticeText] = useState('');
  const [saveMsg, setSaveMsg] = useState<string | null>(null);

  async function refreshAlerts(statusParam: string) {
    try {
      const r = await fetch(`${API_BASE}/alerts?status=${statusParam}`);
      if (r.ok) {
        const d = await r.json();
        setItems(d.items || []);
      }
    } catch {
      // ignore offline error
    }
  }

  useEffect(() => {
    void refreshAlerts(period === 'Active' ? 'active' : 'resolved');
  }, [period]);

  async function submitNotice(e: React.FormEvent) {
    e.preventDefault();
    setSaveMsg(null);
    try {
      const r = await fetch(`${API_BASE}/alerts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          alert_type: 'station_closed',
          entity_type: entityId.includes(':') ? (entityId.startsWith('route') ? 'route' : 'stop') : 'stop',
          entity_id: entityId.trim(),
          title: title.trim() || `Closure at ${entityId.trim()}`,
          notice_text: noticeText.trim(),
          source_url: sourceUrl.trim(),
          notice_time: noticeTime || new Date().toISOString(),
        }),
      });
      if (!r.ok) throw new Error('Rejected');
      setSaveMsg('Closure recorded — the trip planner will now route around this stop.');
      setEntityId('');
      setTitle('');
      setNoticeText('');
      await refreshAlerts('active');
    } catch {
      setSaveMsg('Could not save notice. Please fill in a valid link and details.');
    }
  }

  async function resolve(id: string) {
    await fetch(`${API_BASE}/alerts/${encodeURIComponent(id)}/resolve`, { method: 'POST' });
    await refreshAlerts(period === 'Active' ? 'active' : 'resolved');
  }

  return (
    <>
      <p className="page-intro">
        <strong>What this page does:</strong> Lists confirmed road or Metro closures alongside automatic slowdown
        warnings. Confirmed closures automatically remove affected stops from trip suggestions.
      </p>
      <div className="v3-columns">
        <Panel title="Disruptions &amp; closures">
          <Tabs label="Show alerts" options={['Active', 'Past']} value={period} change={setPeriod} />
          {items.length ? (
            items.map((a) => (
              <div className="lineage-step" key={a.id}>
                <div className="chip-row">
                  <strong>{a.title}</strong>
                  <SourceTag source={a.source_type === 'observed' ? 'Observed' : 'Predicted'} />
                  <small>{a.verification === 'inferred' ? 'possible disruption' : 'confirmed notice'}</small>
                </div>
                <p>{a.notice_text}</p>
                {a.verification === 'manual' && a.status === 'active' && (
                  <button className="v3-secondary" type="button" onClick={() => resolve(a.id)}>
                    Mark reopened
                  </button>
                )}
              </div>
            ))
          ) : (
            <Unavailable>
              {period === 'Active' ? 'No active closures or disruption warnings right now.' : 'No past notices saved.'}
            </Unavailable>
          )}
          <details>
            <summary>How closures change your trip</summary>
            <p>
              Confirmed closures remove the closed stop or line completely and show alternatives. Automatic warnings
              simply flag unusual slowdowns so you can plan around them.
            </p>
          </details>
        </Panel>

        <Panel title="Find alternate routes">
          <p>Whenever a closure is active, the trip planner automatically avoids that stop or route.</p>
          <Link href="/plan" className="text-link">
            Open trip planner <ArrowRight size={15} />
          </Link>
        </Panel>

        <Panel title="Report an official closure">
          <details open>
            <summary>Add closure notice</summary>
            <form onSubmit={submitNotice}>
              <label>
                Official notice link (URL)
                <input type="url" required placeholder="https://traffic.delhipolice.gov.in/..." value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} />
              </label>
              <label>
                Time of notice
                <input type="datetime-local" required value={noticeTime} onChange={(e) => setNoticeTime(e.target.value)} />
              </label>
              <label>
                Closed stop or Metro station ID (e.g. metro:180 or bus:6761)
                <input required value={entityId} onChange={(e) => setEntityId(e.target.value)} />
              </label>
              <label>
                Short title
                <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. ITO Metro gate closed" />
              </label>
              <label>
                What happened
                <textarea required value={noticeText} onChange={(e) => setNoticeText(e.target.value)} />
              </label>
              <button className="v3-primary" type="submit">
                Save closure
              </button>
            </form>
            {saveMsg && <p>{saveMsg}</p>}
          </details>
        </Panel>
      </div>
    </>
  );
}
