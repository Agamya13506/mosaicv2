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
  est_fare_inr?: number;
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
  drive_km?: number;
  mode_badge?: string;
  est_fare_inr?: number;
  p10_s: number;
  p50_s: number;
  p90_s: number;
  overall_success_prob: number;
  why_ranked: string;
  assumptions: string[];
}

function legModeLabel(mode: string): string {
  if (mode === 'walk') return 'Walk';
  if (mode === 'drive') return 'Drive';
  if (mode === 'metro') return 'Metro';
  return 'Bus';
}

const TRAVEL_MODE_LABELS = {
  public: 'Public transit',
  personal: 'Personal vehicle',
  mixed: 'Vehicle + Transit',
} as const;

interface SavedCommute {
  id: string;
  label: string;
  from: string;
  to: string;
  fromId: string;
  toId: string;
  fromLatLon: [number, number] | null;
  toLatLon: [number, number] | null;
  preset: string;
}

interface RiderReportItem {
  id: string;
  category: string;
  label: string;
  target: string;
  note: string;
  minutes_left: number;
}

const SAVED_KEY = 'mosaic_saved_commutes_v1';

function readSavedCommutes(): SavedCommute[] {
  try {
    const raw = localStorage.getItem(SAVED_KEY);
    return raw ? (JSON.parse(raw) as SavedCommute[]) : [];
  } catch {
    return [];
  }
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
  const router = useRouter();
  const { update } = useJourney();
  const [horizon, setHorizon] = useState('30 min');
  const [peakTime, setPeakTime] = useState('Now');
  const [layers, setLayers] = useState(['Routes', 'Stops', 'Vehicles', 'Alerts']);
  const [forecasts, setForecasts] = useState<ForecastRouteItem[]>([]);
  const [fcNote, setFcNote] = useState<string | null>(null);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [savedCommutes, setSavedCommutes] = useState<SavedCommute[]>([]);

  const horizonNum = horizon.startsWith('15') ? 15 : horizon.startsWith('60') ? 60 : 30;
  const hourParam = peakTime === '9 AM' ? '&hour=9' : peakTime === '2 PM' ? '&hour=14' : peakTime === '6 PM' ? '&hour=18' : '';

  useEffect(() => {
    setSavedCommutes(readSavedCommutes());
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(`${API_BASE}/forecast/routes?horizon=${horizonNum}&limit=4${hourParam}`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.items) {
          setForecasts(d.items);
          setFcNote(d.preliminary ? 'Early forecast (collecting more days of history)' : null);
        }
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [horizonNum, hourParam]);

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
      {savedCommutes.length > 0 && (
        <div className="page-intro">
          <strong>Your saved commutes:</strong>{' '}
          <div className="saved-pill-row">
            {savedCommutes.map((c) => (
              <button
                key={c.id}
                type="button"
                className="bus-pill"
                onClick={() => {
                  update({
                    from: c.from,
                    to: c.to,
                    fromId: c.fromId,
                    toId: c.toId,
                    fromLatLon: c.fromLatLon,
                    toLatLon: c.toLatLon,
                    preset: c.preset,
                  });
                  router.push(`/plan?from=${encodeURIComponent(c.from)}&to=${encodeURIComponent(c.to)}&preset=${encodeURIComponent(c.preset)}`);
                }}
              >
                {c.label} <ArrowRight size={13} />
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="v3-columns">
        <Panel title="Expected travel times ahead">
          <Tabs label="Forecast window" options={['15 min', '30 min', '60 min']} value={horizon} change={setHorizon} />
          <Tabs label="Time of day" options={['Now', '9 AM', '2 PM', '6 PM']} value={peakTime} change={setPeakTime} />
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
  const [travelMode, setTravelMode] = useState<'public' | 'personal' | 'mixed'>('public');
  const [stepFree, setStepFree] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const [serviceWarning, setServiceWarning] = useState<string | null>(null);
  const [itineraries, setItineraries] = useState<PlannedItinerary[]>([]);
  const [removed, setRemoved] = useState<Array<{ route_id: string; reason: string }>>([]);
  const [activeClosures, setActiveClosures] = useState<Array<{ title: string; alert_type: string; notice_text: string }>>([]);
  const [savedCommutes, setSavedCommutes] = useState<SavedCommute[]>([]);
  const [copiedPlan, setCopiedPlan] = useState(false);

  async function findJourneys(override?: { from?: string; to?: string; preset?: string }) {
    const qFrom = (override?.from ?? draft.from).trim();
    const qTo = (override?.to ?? draft.to).trim();
    const qPreset = override?.preset ?? draft.preset;
    if (!qFrom || !qTo) return;
    setLoading(true);
    setError(null);
    setSearched(true);
    try {
      let fromId = override ? '' : draft.fromId;
      let toId = override ? '' : draft.toId;
      let fromLL = override ? null : draft.fromLatLon;
      let toLL = override ? null : draft.toLatLon;

      if (!fromId && !fromLL && qFrom) {
        const res = await fetch(`${API_BASE}/stops/search?q=${encodeURIComponent(qFrom)}&limit=1`);
        const data = await res.json();
        const hit = data.items?.[0];
        if (hit) {
          fromLL = [hit.lat, hit.lon];
          if (hit.mode !== 'place') fromId = `${hit.mode}:${hit.stop_id}`;
        }
      }
      if (!toId && !toLL && qTo) {
        const res = await fetch(`${API_BASE}/stops/search?q=${encodeURIComponent(qTo)}&limit=1`);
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
          preset: qPreset,
          travel_mode: travelMode,
          step_free: stepFree,
        }),
      });
      if (!res.ok) throw new Error('Planning request failed');
      const data = await res.json();
      const found: PlannedItinerary[] = data.itineraries || [];
      setItineraries(found);
      setRemoved(data.removed_due_to_closures || []);
      setActiveClosures(data.active_closures || []);
      setServiceWarning(data.service_warning || null);
      if (!found.length) {
        setError(data.message || 'No direct or up to 2-transfer bus/Metro route was found between those two places. Try picking a nearby main road or Metro station.');
      }
      if (found[0]) update({ selectedPlan: found[0] });
    } catch (err) {
      const isNetworkErr = err instanceof TypeError && /fetch|network|failed/i.test(String(err));
      setError(
        isNetworkErr
          ? 'Connection to the trip planner timed out. Check your internet connection and try again.'
          : 'Could not plan this journey right now. The route engine may be warming up — please try again in a moment.'
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setSavedCommutes(readSavedCommutes());
    const params = new URLSearchParams(window.location.search);
    const pFrom = params.get('from')?.trim();
    const pTo = params.get('to')?.trim();
    const pPreset = params.get('preset')?.trim();
    if (pFrom && pTo) {
      update({ from: pFrom, to: pTo, fromId: '', toId: '', fromLatLon: null, toLatLon: null, ...(pPreset ? { preset: pPreset } : {}) });
      void findJourneys({ from: pFrom, to: pTo, preset: pPreset || undefined });
    }
  }, []);

  function saveCurrentCommute() {
    if (!draft.from.trim() || !draft.to.trim()) return;
    const item: SavedCommute = {
      id: `${Date.now()}`,
      label: `${draft.from.trim().slice(0, 18)} → ${draft.to.trim().slice(0, 18)}`,
      from: draft.from.trim(),
      to: draft.to.trim(),
      fromId: draft.fromId,
      toId: draft.toId,
      fromLatLon: draft.fromLatLon,
      toLatLon: draft.toLatLon,
      preset: draft.preset,
    };
    const next = [item, ...savedCommutes.filter((c) => c.label !== item.label)].slice(0, 5);
    setSavedCommutes(next);
    try {
      localStorage.setItem(SAVED_KEY, JSON.stringify(next));
    } catch {}
  }

  function removeSaved(id: string) {
    const next = savedCommutes.filter((c) => c.id !== id);
    setSavedCommutes(next);
    try {
      localStorage.setItem(SAVED_KEY, JSON.stringify(next));
    } catch {}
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
            <div className="chip-row" style={{ justifyContent: 'flex-end' }}>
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
            </div>
            <StopAutocomplete
              label="Going to (area, landmark, or stop)"
              value={draft.to}
              placeholder="Nehru Place, Pratap Nagar, Hauz Khas..."
              onSelect={(to, toId, toLatLon) => update({ to, toId, toLatLon })}
            />
          </div>
          <label style={{ minWidth: 0, maxWidth: '100%' }}>
            When are you leaving?
            <input
              type="datetime-local"
              style={{ minWidth: 0, width: '100%', maxWidth: '100%' }}
              value={draft.departure}
              onChange={(e) => update({ departure: e.target.value })}
            />
          </label>
          <Tabs
            label="How are you traveling?"
            options={['Public transit', 'Personal vehicle', 'Vehicle + Transit']}
            value={TRAVEL_MODE_LABELS[travelMode]}
            change={(label) =>
              setTravelMode(label === 'Personal vehicle' ? 'personal' : label === 'Vehicle + Transit' ? 'mixed' : 'public')
            }
          />
          <Tabs
            label="What matters most"
            options={['Fastest', 'Most reliable', 'Least walking']}
            value={draft.preset}
            change={(preset) => update({ preset })}
          />
          {travelMode !== 'personal' && (
            <label className="step-free-toggle">
              <input type="checkbox" checked={stepFree} onChange={(e) => setStepFree(e.target.checked)} />
              <span style={{ minWidth: 0 }}>Prefer step-free Metro stations with lifts</span>
            </label>
          )}
          <div className="chip-row">
            <button
              className="v3-primary"
              type="button"
              disabled={loading || !draft.from.trim() || !draft.to.trim()}
              onClick={() => void findJourneys()}
            >
              {loading ? 'Finding routes…' : 'Find journeys'} <ArrowRight size={15} />
            </button>
            <button
              className="v3-secondary"
              type="button"
              disabled={!draft.from.trim() || !draft.to.trim()}
              onClick={saveCurrentCommute}
            >
              Save commute
            </button>
          </div>
          {savedCommutes.length > 0 && (
            <div className="saved-pill-row">
              {savedCommutes.map((c) => (
                <span key={c.id} className="chip-row" style={{ maxWidth: '100%' }}>
                  <button
                    type="button"
                    className="bus-pill"
                    style={{ maxWidth: '100%', minWidth: 0 }}
                    onClick={() => {
                      update({
                        from: c.from,
                        to: c.to,
                        fromId: c.fromId,
                        toId: c.toId,
                        fromLatLon: c.fromLatLon,
                        toLatLon: c.toLatLon,
                        preset: c.preset,
                      });
                      void findJourneys({ from: c.from, to: c.to, preset: c.preset });
                    }}
                  >
                    {c.label}
                  </button>
                  <button type="button" className="swap" aria-label={`Remove ${c.label}`} onClick={() => removeSaved(c.id)}>
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}
          {serviceWarning && <p className="notice-banner">{serviceWarning}</p>}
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
                    {it.mode_badge ? <span className="fare-pill">{it.mode_badge}</span> : null}
                    <strong>
                      {it.legs.map((l) => `${legModeLabel(l.mode)} ${l.route_name}`).join(' → ')}
                    </strong>
                    {it.est_fare_inr ? <span className="fare-pill">~₹{it.est_fare_inr} est.</span> : null}
                    <SourceTag
                      source={
                        it.legs.some((l) => l.live_data)
                          ? 'Predicted'
                          : it.legs.every((l) => l.mode === 'drive' || l.mode === 'walk')
                            ? 'Estimated'
                            : 'Scheduled'
                      }
                    />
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
                    <button
                      className="v3-secondary"
                      type="button"
                      onClick={() => {
                        const url = `${window.location.origin}/plan?from=${encodeURIComponent(draft.from)}&to=${encodeURIComponent(draft.to)}&preset=${encodeURIComponent(draft.preset)}`;
                        void navigator.clipboard?.writeText(url);
                        setCopiedPlan(true);
                        window.setTimeout(() => setCopiedPlan(false), 2000);
                      }}
                    >
                      {copiedPlan ? 'Link copied!' : 'Copy link'}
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
                      Step {i + 1}: {legModeLabel(leg.mode)} {leg.route_name}
                    </strong>
                    <SourceTag
                      source={leg.live_data ? 'Predicted' : leg.mode === 'walk' || leg.mode === 'drive' ? 'Estimated' : 'Scheduled'}
                    />
                    {leg.scheduled_only && leg.mode !== 'walk' && leg.mode !== 'drive' && <small>Timetable only</small>}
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
              {plan.est_fare_inr ? (
                <Metric title="Approximate total fare" source="Estimated" value={`~₹${plan.est_fare_inr}`} />
              ) : null}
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
  const [reports, setReports] = useState<RiderReportItem[]>([]);
  const [repCategory, setRepCategory] = useState<'crowded_bus' | 'ac_issue' | 'stop_blocked' | 'heavy_traffic'>('crowded_bus');
  const [repTarget, setRepTarget] = useState('');
  const [repNote, setRepNote] = useState('');
  const [repMsg, setRepMsg] = useState<string | null>(null);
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

  async function refreshReports() {
    try {
      const r = await fetch(`${API_BASE}/reports`);
      if (r.ok) {
        const d = await r.json();
        setReports(d.items || []);
      }
    } catch {}
  }

  useEffect(() => {
    void refreshAlerts(period === 'Active' ? 'active' : 'resolved');
    void refreshReports();
  }, [period]);

  async function submitRiderReport(e: React.FormEvent) {
    e.preventDefault();
    if (!repTarget.trim()) return;
    setRepMsg(null);
    try {
      const r = await fetch(`${API_BASE}/reports`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category: repCategory, target: repTarget.trim(), note: repNote.trim() }),
      });
      if (!r.ok) throw new Error('Failed');
      setRepTarget('');
      setRepNote('');
      setRepMsg('Shared! Visible for 45 minutes as an unverified rider note.');
      await refreshReports();
    } catch {
      setRepMsg('Could not submit rider note right now.');
    }
  }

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
                  <small>{a.verification === 'inferred' ? 'flagged by our system' : 'confirmed by our team'}</small>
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
              {period === 'Active' ? 'No delays or closures reported right now. Routes are running normally.' : 'No past notices on record.'}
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

        <Panel title="Quick rider notes (unverified · 45 min)">
          <p><small>Quick updates from commuters (crowded bus, broken AC, gate blocked). Automatically expire after 45 minutes and stay separate from official closures.</small></p>
          <form onSubmit={submitRiderReport}>
            <div className="bus-pill-row">
              {([
                ['crowded_bus', 'Bus crowded'],
                ['ac_issue', 'AC not working'],
                ['stop_blocked', 'Stop / gate blocked'],
                ['heavy_traffic', 'Heavy road traffic'],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className="bus-pill"
                  aria-pressed={repCategory === key}
                  onClick={() => setRepCategory(key)}
                >
                  {label}
                </button>
              ))}
            </div>
            <label>
              Bus route or stop name (e.g. Bus 295 or Rajiv Chowk)
              <input required value={repTarget} onChange={(e) => setRepTarget(e.target.value)} placeholder="Bus 295, ITO, Kashmere Gate..." />
            </label>
            <label>
              Optional note
              <input value={repNote} onChange={(e) => setRepNote(e.target.value)} placeholder="Long queue at gate 3..." />
            </label>
            <button className="v3-primary" type="submit">Share rider note</button>
          </form>
          {repMsg && <p role="status">{repMsg}</p>}
          {reports.length > 0 && (
            <div className="capsule-list">
              {reports.map((rep) => (
                <div key={rep.id} className="capsule-row">
                  <div className="chip-row">
                    <strong>{rep.label} · {rep.target}</strong>
                    <SourceTag source="Observed" />
                    <small>Unverified · {rep.minutes_left}m left</small>
                  </div>
                  {rep.note && <p>{rep.note}</p>}
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel title="Report an official closure">
          <details open>
            <summary>Add closure notice</summary>
            <form onSubmit={submitNotice}>
              <label>
                Official notice link (URL)
                <input type="url" required placeholder="https://traffic.delhipolice.gov.in/..." value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} />
              </label>
              <label style={{ minWidth: 0, maxWidth: '100%' }}>
                Time of notice
                <input
                  type="datetime-local"
                  style={{ minWidth: 0, width: '100%', maxWidth: '100%' }}
                  required
                  value={noticeTime}
                  onChange={(e) => setNoticeTime(e.target.value)}
                />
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
