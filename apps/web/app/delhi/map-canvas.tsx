'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowRight, Bus, ChevronDown, ChevronUp, Layers, MapPin, Navigation, Route, X } from 'lucide-react';
import { SourceTag, Tabs } from './parts';
import { useJourney } from './shell';

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');
const MAP_STYLE = process.env.NEXT_PUBLIC_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/positron';
const MAPLIBRE_VERSION = '4.7.1';

const OSM_FALLBACK_STYLE = {
  version: 8,
  sources: {
    osm: {
      type: 'raster',
      tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
      tileSize: 256,
      attribution: '© OpenStreetMap contributors',
    },
  },
  layers: [{ id: 'osm-tiles', type: 'raster', source: 'osm' }],
};

interface GeoCollection {
  type: 'FeatureCollection';
  features: Array<{
    type: 'Feature';
    geometry: { type: string; coordinates: unknown };
    properties: Record<string, string>;
  }>;
}

interface LiveVehicle {
  vehicle_id: string;
  route_id: string | null;
  lat: number;
  lon: number;
  speed_kmh?: number | null;
  bearing_deg?: number | null;
  feed_ts: string;
}

interface SearchHit {
  stop_id: string;
  stop_name: string;
  lat: number;
  lon: number;
  mode: string;
}

interface PlanLegShape {
  mode?: string;
  route_id?: string;
  route_name?: string;
  from_stop_name?: string;
  to_stop_name?: string;
  stops_count?: number;
  est_fare_inr?: number;
  p10_s?: number;
  p50_s?: number;
  p90_s?: number;
  live_data?: boolean;
  scheduled_only?: boolean;
  step_free_lifts?: boolean | null;
  accessibility_note?: string | null;
  coordinates?: [number, number][];
  stops?: Array<{ stop_id: string; stop_name: string; lat: number; lon: number }>;
}

interface SelectedPlanShape {
  id?: string;
  transfers?: number;
  walk_m?: number;
  est_fare_inr?: number;
  p10_s?: number;
  p50_s?: number;
  p90_s?: number;
  overall_success_prob?: number;
  why_ranked?: string;
  legs?: PlanLegShape[];
}

interface RouteSearchHit {
  route_id: string;
  short_name: string;
  long_name: string;
  mode: string;
  stop_count: number;
  live_buses: number;
}

interface TrackedStop {
  seq: number;
  stop_id: string;
  stop_name: string;
  lat: number;
  lon: number;
  step_s: number;
  cum_p10_s: number;
  cum_p50_s: number;
  cum_p90_s: number;
  has_lift: boolean | null;
}

interface UpcomingStopEta {
  seq: number;
  stop_id: string;
  stop_name: string;
  eta_s: number;
  p10_s: number;
  p90_s: number;
  eta_ist: string;
}

interface TrackedLiveBus {
  vehicle_id: string;
  lat: number;
  lon: number;
  speed_kmh: number | null;
  bearing_deg: number | null;
  feed_ts: string;
  nearest_stop_name: string | null;
  next_stop_name: string | null;
  eta_next_stop_s: number | null;
  upcoming_stops: UpcomingStopEta[];
}

interface TrackedRouteData {
  route_id: string;
  short_name: string;
  long_name: string;
  mode: 'bus' | 'metro';
  source_type: 'observed' | 'predicted' | 'scheduled';
  has_live_model: boolean;
  scheduled_headway_s: number;
  total_duration_s: { p10: number; p50: number; p90: number };
  coordinates: [number, number][];
  stops: TrackedStop[];
  live_buses: TrackedLiveBus[];
  reliability?: { headway_cv?: number | null; bunching_rate?: number | null; expected_random_wait_s?: number | null } | null;
  live_note: string;
}

function compassLabel(deg: number | null | undefined): string | null {
  if (deg == null || Number.isNaN(deg)) return null;
  const dirs = ['North', 'NE', 'East', 'SE', 'South', 'SW', 'West', 'NW'];
  return dirs[Math.round(((deg % 360) / 45)) % 8];
}

interface AlertPin {
  id: string;
  title: string;
  notice_text: string;
  verification: string;
  entity_id: string;
  lat?: number | null;
  lon?: number | null;
}

interface InspectedItem {
  kind: 'bus' | 'stop' | 'alert';
  title: string;
  subtitle: string;
  detail: string;
  source: 'Observed' | 'Scheduled' | 'Predicted';
  stopId?: string;
  stopName?: string;
  routeId?: string;
  vehicleId?: string;
  lat?: number;
  lon?: number;
}

interface MarkerInstance {
  setLngLat: (lngLat: [number, number]) => MarkerInstance;
  addTo: (map: MapInstance) => MarkerInstance;
  remove: () => void;
}

interface MapFeatureEvent {
  features?: Array<{ properties?: Record<string, string | number | null>; geometry?: { coordinates?: number[] } }>;
}

interface MapInstance {
  addControl: (c: unknown, pos?: string) => void;
  addSource: (id: string, spec: unknown) => void;
  addLayer: (spec: unknown) => void;
  getSource: (id: string) => { setData: (data: unknown) => void } | undefined;
  getLayer: (id: string) => unknown;
  setLayoutProperty: (id: string, prop: string, val: string) => void;
  setPaintProperty: (id: string, prop: string, val: unknown) => void;
  setStyle: (style: unknown) => void;
  flyTo: (opts: { center: [number, number]; zoom?: number }) => void;
  fitBounds: (bounds: [[number, number], [number, number]], opts?: { padding?: number; maxZoom?: number }) => void;
  getCanvas: () => HTMLCanvasElement;
  resize: () => void;
  on: (evt: string, layerOrCb: unknown, cb?: (e: MapFeatureEvent) => void) => void;
  remove: () => void;
}

declare global {
  interface Window {
    maplibregl?: {
      Map: new (opts: Record<string, unknown>) => MapInstance;
      NavigationControl: new (opts?: Record<string, unknown>) => unknown;
      Marker: new (opts?: { element?: HTMLElement }) => MarkerInstance;
    };
  }
}

function toVehicleGeoJson(items: LiveVehicle[]) {
  return {
    type: 'FeatureCollection',
    features: items
      .filter((v) => v.lat >= 28.1 && v.lat <= 29.6 && v.lon >= 76.5 && v.lon <= 77.6)
      .map((v) => ({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [v.lon, v.lat] },
        properties: {
          vehicle_id: v.vehicle_id,
          route_id: v.route_id ?? 'Unknown',
          speed_kmh: v.speed_kmh ?? null,
          bearing_deg: v.bearing_deg ?? null,
          slow: v.speed_kmh != null && v.speed_kmh < 6 ? 1 : 0,
          feed_ts: v.feed_ts,
        },
      })),
  };
}

function toPlanGeoJson(plan: SelectedPlanShape | null | undefined) {
  const features: Array<{ type: 'Feature'; geometry: { type: string; coordinates: unknown }; properties: Record<string, string | number> }> = [];
  for (const leg of plan?.legs ?? []) {
    const coords = leg.coordinates ?? [];
    if (coords.length >= 2) {
      features.push({
        type: 'Feature',
        geometry: { type: 'LineString', coordinates: coords },
        properties: { kind: 'leg', mode: leg.mode || 'bus', route_name: leg.route_name || '' },
      });
      const legStops = leg.stops && leg.stops.length >= 2
        ? leg.stops
        : coords.map((c, idx) => ({
          stop_id: `pt-${idx}`,
          stop_name: idx === 0 ? (leg.from_stop_name || 'Start') : idx === coords.length - 1 ? (leg.to_stop_name || 'End') : `Stop ${idx + 1}`,
          lat: c[1],
          lon: c[0],
        }));
      legStops.forEach((st, idx) => {
        const isEdge = idx === 0 || idx === legStops.length - 1;
        features.push({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [st.lon, st.lat] },
          properties: {
            kind: isEdge ? 'endpoint' : 'plan-stop',
            label: st.stop_name,
            route_name: leg.route_name || '',
            mode: leg.mode || 'bus',
            seq: idx + 1,
          },
        });
      });
    }
  }
  return { type: 'FeatureCollection', features };
}

function legModeColor(mode: string): string {
  if (mode === 'metro') return '#223548';
  if (mode === 'drive') return '#D9822B';
  if (mode === 'walk') return '#7DA7D9';
  return '#4A7BB8';
}

function TripTravelFigure({ plan }: { plan: SelectedPlanShape }) {
  const legs = plan.legs ?? [];
  if (!legs.length) return null;
  const totalS = Math.max(1, legs.reduce((acc, l) => acc + (l.p50_s || 180), 0));
  const width = 320;
  const left = 14;
  const right = width - 14;
  const span = right - left;
  const minSeg = Math.min(24, span / Math.max(1, legs.length));
  const flexSpan = Math.max(0, span - minSeg * legs.length);
  let cursor = left;

  const nodes: Array<{ x: number; label: string; kind: 'start' | 'xfer' | 'end' }> = [
    { x: left, label: legs[0].from_stop_name || 'Start', kind: 'start' },
  ];
  const segments: Array<{ x1: number; x2: number; mode: string; label: string; dur: string }> = [];

  legs.forEach((leg, i) => {
    const segW = i === legs.length - 1 ? right - cursor : minSeg + ((leg.p50_s || 180) / totalS) * flexSpan;
    const nextX = i === legs.length - 1 ? right : cursor + segW;
    segments.push({
      x1: cursor,
      x2: nextX,
      mode: leg.mode || 'bus',
      label:
        leg.mode === 'walk'
          ? `Walk ${leg.route_name || ''}`.trim()
          : leg.mode === 'drive'
            ? `Drive ${leg.route_name || ''}`.trim()
            : `${leg.mode === 'metro' ? 'M' : 'B'} ${leg.route_name || ''}`.trim(),
      dur: fmtMin(leg.p50_s),
    });
    cursor = nextX;
    nodes.push({
      x: cursor,
      label: leg.to_stop_name || (i === legs.length - 1 ? 'End' : `Stop ${i + 1}`),
      kind: i === legs.length - 1 ? 'end' : 'xfer',
    });
  });

  const uniqueStops: string[] = [];
  for (const node of nodes) {
    if (uniqueStops[uniqueStops.length - 1] !== node.label) {
      uniqueStops.push(node.label);
    }
  }

  return (
    <figure className="travel-figure" aria-label="Visual journey overview">
      <svg viewBox={`0 0 ${width} 26`} role="img" aria-label="Journey route legs and stops diagram">
        {segments.map((s, idx) => (
          <line
            key={idx}
            x1={s.x1}
            y1={13}
            x2={s.x2}
            y2={13}
            stroke={legModeColor(s.mode)}
            strokeWidth={s.mode === 'walk' ? 4 : 6}
            strokeDasharray={s.mode === 'walk' ? '5 4' : undefined}
            strokeLinecap="round"
          />
        ))}
        {nodes.map((n, idx) => (
          <circle
            key={idx}
            cx={n.x}
            cy={13}
            r={n.kind === 'xfer' ? 5 : 6.5}
            fill={n.kind === 'start' ? '#FFF7CC' : n.kind === 'end' ? '#E06D53' : '#FFFFFF'}
            stroke="#223548"
            strokeWidth={2}
          >
            <title>{n.label}</title>
          </circle>
        ))}
      </svg>
      <div className="travel-figure-legs" aria-label="Journey legs">
        {segments.map((s, idx) => (
          <span key={idx} className="travel-leg-chip">
            <span className="travel-leg-dot" style={{ background: legModeColor(s.mode) }} aria-hidden="true" />
            <span>
              {s.label} · {s.dur}
            </span>
          </span>
        ))}
      </div>
      <div className="travel-figure-stops" aria-label="Journey stops">
        {uniqueStops.map((stop, idx) => (
          <span key={`${stop}-${idx}`} className="travel-stop-item">
            {idx > 0 && (
              <span className="travel-stop-sep" aria-hidden="true">
                →
              </span>
            )}
            <span>{stop}</span>
          </span>
        ))}
      </div>
      <figcaption className="travel-figure-caption">
        <span>Start → {legs.filter((l) => l.mode !== 'walk').length > 1 ? `${legs.filter((l) => l.mode !== 'walk').length - 1} change → ` : ''}Destination</span>
        <strong>
          {fmtMin(plan.p50_s)} ({fmtMin(plan.p10_s)}–{fmtMin(plan.p90_s)})
        </strong>
      </figcaption>
    </figure>
  );
}

function RouteProgressFigure({
  tracked,
  activeBusId,
  onSelectBus,
}: {
  tracked: TrackedRouteData;
  activeBusId: string | null;
  onSelectBus: (bus: TrackedLiveBus) => void;
}) {
  const totalStops = Math.max(2, tracked.stops.length);
  const width = 320;
  const left = 14;
  const right = width - 14;
  const span = right - left;
  const firstStop = tracked.stops[0]?.stop_name || 'Start';
  const lastStop = tracked.stops[tracked.stops.length - 1]?.stop_name || 'End';
  const selectedBus = tracked.live_buses.find((b) => b.vehicle_id === activeBusId) ?? null;

  return (
    <figure className="travel-figure" aria-label="Live bus positions along route">
      <svg viewBox={`0 0 ${width} 26`} role="img" aria-label="Tracked route line with live bus markers">
        <line x1={left} y1={13} x2={right} y2={13} stroke="#7DA7D9" strokeWidth={5} strokeLinecap="round" />
        <circle cx={left} cy={13} r={5.5} fill="#FFFFFF" stroke="#223548" strokeWidth={2} />
        <circle cx={right} cy={13} r={5.5} fill="#FFFFFF" stroke="#223548" strokeWidth={2} />
        {tracked.live_buses.map((b) => {
          const seq = b.upcoming_stops[0]?.seq ?? Math.max(1, Math.round(totalStops / 2));
          const ratio = Math.max(0.03, Math.min(0.97, (seq - 1) / (totalStops - 1)));
          const cx = left + ratio * span;
          const isSel = b.vehicle_id === activeBusId;
          return (
            <g
              key={b.vehicle_id}
              role="button"
              tabIndex={0}
              aria-label={`Select bus ${b.vehicle_id}`}
              style={{ cursor: 'pointer' }}
              onClick={() => onSelectBus(b)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectBus(b);
                }
              }}
            >
              <circle
                cx={cx}
                cy={13}
                r={isSel ? 8.5 : 6.5}
                fill={isSel ? '#E06D53' : '#FFF7CC'}
                stroke="#223548"
                strokeWidth={2}
              >
                <title>{b.vehicle_id}</title>
              </circle>
            </g>
          );
        })}
      </svg>
      {selectedBus && (
        <div className="travel-figure-legs" aria-label="Selected bus">
          <span className="travel-leg-chip">
            <span className="travel-leg-dot" style={{ background: '#E06D53' }} aria-hidden="true" />
            <span>
              Bus {selectedBus.vehicle_id}
              {selectedBus.nearest_stop_name ? ` · near ${selectedBus.nearest_stop_name}` : ''}
            </span>
          </span>
        </div>
      )}
      <div className="travel-figure-stops" aria-label="Route endpoints">
        <span className="travel-stop-item">{firstStop}</span>
        <span className="travel-stop-item">
          <span className="travel-stop-sep" aria-hidden="true">
            →
          </span>
          <span>{lastStop}</span>
        </span>
      </div>
      <figcaption className="travel-figure-caption">
        <span>{tracked.stops.length} stops total</span>
        <strong>{tracked.live_buses.length} active bus(es)</strong>
      </figcaption>
    </figure>
  );
}

function toTrackedGeoJson(tracked: TrackedRouteData | null) {
  const features: Array<{ type: 'Feature'; geometry: { type: string; coordinates: unknown }; properties: Record<string, unknown> }> = [];
  if (!tracked) return { type: 'FeatureCollection', features };
  if (tracked.coordinates.length >= 2) {
    features.push({
      type: 'Feature',
      geometry: { type: 'LineString', coordinates: tracked.coordinates },
      properties: { kind: 'track-line', mode: tracked.mode },
    });
  }
  for (const s of tracked.stops) {
    features.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [s.lon, s.lat] },
      properties: { kind: 'track-stop', stop_id: s.stop_id, name: s.stop_name, seq: s.seq },
    });
  }
  for (const b of tracked.live_buses) {
    features.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [b.lon, b.lat] },
      properties: { kind: 'track-bus', vehicle_id: b.vehicle_id, speed_kmh: b.speed_kmh },
    });
  }
  return { type: 'FeatureCollection', features };
}

function fmtMin(sec: number | null | undefined): string {
  if (sec == null || Number.isNaN(sec)) return '—';
  const m = Math.max(1, Math.round(sec / 60));
  return `${m} min`;
}

function toAlertsGeoJson(alerts: AlertPin[]) {
  return {
    type: 'FeatureCollection',
    features: alerts
      .filter((a) => a.lat != null && a.lon != null)
      .map((a) => ({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [a.lon, a.lat] },
        properties: {
          id: a.id,
          title: a.title,
          notice_text: a.notice_text,
          verification: a.verification,
          entity_id: a.entity_id,
        },
      })),
  };
}

function loadMapLibre(): Promise<NonNullable<Window['maplibregl']>> {
  if (typeof window !== 'undefined' && window.maplibregl) {
    return Promise.resolve(window.maplibregl);
  }
  return new Promise((resolve, reject) => {
    if (!document.querySelector('link[data-maplibre]')) {
      const css = document.createElement('link');
      css.rel = 'stylesheet';
      css.href = `https://unpkg.com/maplibre-gl@${MAPLIBRE_VERSION}/dist/maplibre-gl.css`;
      css.dataset.maplibre = '1';
      document.head.appendChild(css);
    }
    const existing = document.querySelector<HTMLScriptElement>('script[data-maplibre]');
    if (existing) {
      existing.addEventListener('load', () => window.maplibregl && resolve(window.maplibregl));
      existing.addEventListener('error', reject);
      return;
    }
    const script = document.createElement('script');
    script.src = `https://unpkg.com/maplibre-gl@${MAPLIBRE_VERSION}/dist/maplibre-gl.js`;
    script.async = true;
    script.dataset.maplibre = '1';
    script.onload = () => (window.maplibregl ? resolve(window.maplibregl) : reject(new Error('MapLibre unavailable')));
    script.onerror = reject;
    document.head.appendChild(script);
  });
}

export function DelhiAtlas({
  layers,
  onToggleLayer,
}: {
  layers: string[];
  onToggleLayer: (layer: string) => void;
}) {
  const router = useRouter();
  const { draft, update } = useJourney();
  const selectedPlan = draft.selectedPlan as SelectedPlanShape | null;
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapInstance | null>(null);
  const trackMarkersRef = useRef<Record<string, { marker: MarkerInstance; el: HTMLButtonElement }>>({});
  const [modeFilter, setModeFilter] = useState('All');
  const [searchQuery, setSearchQuery] = useState('');
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [routeQuery, setRouteQuery] = useState('');
  const [routeDropdownOpen, setRouteDropdownOpen] = useState(false);
  const [routeHits, setRouteHits] = useState<RouteSearchHit[]>([]);
  const [trackedRouteId, setTrackedRouteId] = useState<string | null>(null);
  const [trackedRoute, setTrackedRoute] = useState<TrackedRouteData | null>(null);
  const [selectedLiveBusId, setSelectedLiveBusId] = useState<string | null>(null);
  const [sideTab, setSideTab] = useState<'Trip steps' | 'Route tracker'>('Trip steps');
  const [copiedTrack, setCopiedTrack] = useState(false);
  const [mapReady, setMapReady] = useState(false);
  const [dockCollapsed, setDockCollapsed] = useState(false);

  useEffect(() => {
    if (window.matchMedia('(max-width: 780px)').matches) {
      setDockCollapsed(true);
    }
    const tr = new URLSearchParams(window.location.search).get('track')?.trim();
    if (tr) {
      setTrackedRouteId(tr);
      setRouteQuery(tr.replace(/^(bus|metro):/i, ''));
    }
  }, []);
  const [mapError, setMapError] = useState(false);
  const [vehicles, setVehicles] = useState<LiveVehicle[]>([]);
  const [geo, setGeo] = useState<GeoCollection | null>(null);
  const [alerts, setAlerts] = useState<AlertPin[]>([]);
  const [selected, setSelected] = useState<InspectedItem | null>(null);
  const [lastFeedTs, setLastFeedTs] = useState<string | null>(null);
  const [streamStatus, setStreamStatus] = useState<'connecting' | 'live' | 'snapshot'>('connecting');

  useEffect(() => {
    let cancelled = false;
    let ro: ResizeObserver | null = null;
    let resizeRaf = 0;
    let fallbackTimer: number | null = null;

    loadMapLibre()
      .then((ml) => {
        if (cancelled || !containerRef.current || mapRef.current) return;
        const map = new ml.Map({
          container: containerRef.current,
          style: MAP_STYLE,
          center: [77.209, 28.6139],
          zoom: 11.2,
          attributionControl: true,
        });
        map.addControl(new ml.NavigationControl({ showCompass: false }), 'bottom-right');

        let switchedToOsm = false;
        const useOsmFallback = () => {
          if (switchedToOsm || cancelled) return;
          switchedToOsm = true;
          map.setStyle(OSM_FALLBACK_STYLE);
        };

        const attachDataLayers = () => {
          if (cancelled || map.getSource('mosaic-network')) return;
          map.addSource('mosaic-network', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: [] },
          });
          map.addLayer({
            id: 'routes-bus',
            type: 'line',
            source: 'mosaic-network',
            filter: ['all', ['==', ['get', 'kind'], 'route'], ['==', ['get', 'mode'], 'bus']],
            paint: { 'line-color': '#4A7BB8', 'line-width': 2.4, 'line-opacity': 0.75 },
          });
          map.addLayer({
            id: 'routes-metro',
            type: 'line',
            source: 'mosaic-network',
            filter: ['all', ['==', ['get', 'kind'], 'route'], ['==', ['get', 'mode'], 'metro']],
            paint: { 'line-color': '#223548', 'line-width': 3.4, 'line-opacity': 0.92 },
          });
          map.addLayer({
            id: 'stops-layer',
            type: 'circle',
            source: 'mosaic-network',
            filter: ['==', ['get', 'kind'], 'stop'],
            paint: {
              'circle-radius': 4,
              'circle-color': '#FFFFFF',
              'circle-stroke-color': '#2F4860',
              'circle-stroke-width': 1.4,
            },
          });
          map.addSource('mosaic-vehicles', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: [] },
          });
          map.addLayer({
            id: 'vehicles-layer',
            type: 'circle',
            source: 'mosaic-vehicles',
            paint: {
              'circle-radius': 5.4,
              'circle-color': ['case', ['==', ['get', 'slow'], 1], '#E06D53', '#FFF7CC'],
              'circle-stroke-color': '#223548',
              'circle-stroke-width': 1.6,
            },
          });
          map.addSource('mosaic-plan', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: [] },
          });
          map.addLayer({
            id: 'routes-planned-glow',
            type: 'line',
            source: 'mosaic-plan',
            filter: ['==', ['get', 'kind'], 'leg'],
            paint: { 'line-color': '#FFF7CC', 'line-width': 10.5, 'line-opacity': 0.92 },
          });
          map.addLayer({
            id: 'routes-planned',
            type: 'line',
            source: 'mosaic-plan',
            filter: ['==', ['get', 'kind'], 'leg'],
            paint: {
              'line-color': ['case', ['==', ['get', 'mode'], 'drive'], '#D9822B', '#223548'],
              'line-width': 5.2,
              'line-opacity': 0.98,
            },
          });
          map.addLayer({
            id: 'plan-stops',
            type: 'circle',
            source: 'mosaic-plan',
            filter: ['==', ['get', 'kind'], 'plan-stop'],
            paint: {
              'circle-radius': 5.4,
              'circle-color': '#FFFFFF',
              'circle-stroke-color': '#223548',
              'circle-stroke-width': 2.0,
            },
          });
          map.addLayer({
            id: 'plan-endpoints',
            type: 'circle',
            source: 'mosaic-plan',
            filter: ['==', ['get', 'kind'], 'endpoint'],
            paint: {
              'circle-radius': 8.6,
              'circle-color': '#FFF7CC',
              'circle-stroke-color': '#223548',
              'circle-stroke-width': 2.6,
            },
          });
          map.addSource('mosaic-plan-traveler', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: [] },
          });
          map.addLayer({
            id: 'plan-traveler',
            type: 'circle',
            source: 'mosaic-plan-traveler',
            paint: {
              'circle-radius': 7.5,
              'circle-color': '#E06D53',
              'circle-stroke-color': '#FFF7CC',
              'circle-stroke-width': 3.2,
            },
          });
          map.addSource('mosaic-track', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: [] },
          });
          map.addLayer({
            id: 'track-line',
            type: 'line',
            source: 'mosaic-track',
            filter: ['==', ['get', 'kind'], 'track-line'],
            paint: { 'line-color': '#4A7BB8', 'line-width': 5.0, 'line-opacity': 0.92 },
          });
          map.addLayer({
            id: 'track-stops',
            type: 'circle',
            source: 'mosaic-track',
            filter: ['==', ['get', 'kind'], 'track-stop'],
            paint: {
              'circle-radius': 4.8,
              'circle-color': '#FFFFFF',
              'circle-stroke-color': '#223548',
              'circle-stroke-width': 1.8,
            },
          });
          map.addLayer({
            id: 'track-buses',
            type: 'circle',
            source: 'mosaic-track',
            filter: ['==', ['get', 'kind'], 'track-bus'],
            paint: {
              'circle-radius': 8.5,
              'circle-color': '#FFF7CC',
              'circle-stroke-color': '#223548',
              'circle-stroke-width': 2.6,
            },
          });
          map.addSource('mosaic-alerts', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: [] },
          });
          map.addLayer({
            id: 'alerts-layer',
            type: 'circle',
            source: 'mosaic-alerts',
            paint: {
              'circle-radius': 8.5,
              'circle-color': '#E8D98A',
              'circle-stroke-color': '#223548',
              'circle-stroke-width': 2.2,
              'circle-opacity': 0.85,
            },
          });

          // Interactive inspection on click
          for (const lid of ['vehicles-layer', 'stops-layer', 'alerts-layer', 'plan-stops', 'plan-endpoints', 'track-stops']) {
            map.on('mouseenter', lid, () => {
              map.getCanvas().style.cursor = 'pointer';
            });
            map.on('mouseleave', lid, () => {
              map.getCanvas().style.cursor = '';
            });
          }

          for (const lid of ['plan-stops', 'plan-endpoints', 'track-stops']) {
            map.on('click', lid, (e: MapFeatureEvent) => {
              const p = e.features?.[0]?.properties;
              if (!p) return;
              const sname = String(p.label || p.name || 'Stop');
              setSelected({
                kind: 'stop',
                title: sname,
                subtitle: p.route_name ? `Stop on ${p.mode === 'metro' ? 'Metro' : 'Bus'} ${p.route_name}` : 'Selected route stop',
                detail: p.seq != null ? `Stop #${p.seq} along this highlighted route.` : 'Stop along the highlighted route.',
                source: 'Scheduled',
              });
            });
          }

          map.on('click', 'vehicles-layer', (e: MapFeatureEvent) => {
            const p = e.features?.[0]?.properties;
            if (!p) return;
            const timeStr = p.feed_ts
              ? new Date(String(p.feed_ts)).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' })
              : 'recent';
            const spd = typeof p.speed_kmh === 'number' ? p.speed_kmh : p.speed_kmh != null ? Number(p.speed_kmh) : null;
            const brg = compassLabel(typeof p.bearing_deg === 'number' ? p.bearing_deg : p.bearing_deg != null ? Number(p.bearing_deg) : null);
            const moveText =
              spd != null && Number.isFinite(spd)
                ? `Moving at ~${spd.toFixed(1)} km/h${brg ? ` heading ${brg}` : ''}${spd < 6 ? ' (moving slowly)' : ''}. `
                : '';
            const coords = e.features?.[0]?.geometry?.coordinates;
            setSelected({
              kind: 'bus',
              title: `Live bus ${p.vehicle_id}`,
              subtitle: `Serving Delhi bus route ${p.route_id}`,
              detail: `${moveText}Last GPS report at ${timeStr} IST.`,
              source: 'Observed',
              routeId: p.route_id ? String(p.route_id) : undefined,
              vehicleId: p.vehicle_id ? String(p.vehicle_id) : undefined,
              lat: coords?.[1],
              lon: coords?.[0],
            });
          });

          map.on('click', 'stops-layer', (e: MapFeatureEvent) => {
            const f = e.features?.[0];
            const p = f?.properties;
            const coords = f?.geometry?.coordinates;
            if (!p) return;
            const sname = String(p.name || p.stop_id || 'Stop');
            setSelected({
              kind: 'stop',
              title: sname,
              subtitle: p.mode === 'metro' ? 'Delhi Metro station (scheduled)' : 'Delhi bus stop (scheduled)',
              detail: 'Use this station or stop directly as your journey start or destination.',
              source: 'Scheduled',
              stopId: p.stop_id != null ? String(p.stop_id) : undefined,
              stopName: sname,
              lat: coords?.[1],
              lon: coords?.[0],
            });
          });

          map.on('click', 'alerts-layer', (e: MapFeatureEvent) => {
            const p = e.features?.[0]?.properties;
            if (!p) return;
            setSelected({
              kind: 'alert',
              title: String(p.title || 'Network notice'),
              subtitle: p.verification === 'inferred' ? 'Our system flagged a possible delay here' : 'Confirmed closure or service notice',
              detail: String(p.notice_text || 'Check the Alerts screen for details and alternate journeys.'),
              source: p.verification === 'inferred' ? 'Predicted' : 'Observed',
            });
          });

          map.resize();
          setMapReady(true);
        };

        map.on('load', () => {
          if (fallbackTimer) window.clearTimeout(fallbackTimer);
          attachDataLayers();
        });
        map.on('style.load', () => attachDataLayers());
        map.on('error', () => {
          if (!map.getSource('mosaic-network')) useOsmFallback();
        });
        fallbackTimer = window.setTimeout(() => {
          if (!map.getSource('mosaic-network')) useOsmFallback();
        }, 4000);

        const scheduleResize = () => {
          cancelAnimationFrame(resizeRaf);
          resizeRaf = requestAnimationFrame(() => {
            if (!cancelled) map.resize();
          });
        };
        ro = new ResizeObserver(scheduleResize);
        ro.observe(containerRef.current);
        mapRef.current = map;
      })
      .catch(() => {
        if (!cancelled) setMapError(true);
      });

    return () => {
      cancelled = true;
      cancelAnimationFrame(resizeRaf);
      if (fallbackTimer) window.clearTimeout(fallbackTimer);
      ro?.disconnect();
      Object.values(trackMarkersRef.current).forEach((m) => m.marker.remove());
      trackMarkersRef.current = {};
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    fetch(`${API_BASE}/network/geojson?mode=all&limit=50`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.features) setGeo(data);
      })
      .catch(() => undefined);

    fetch(`${API_BASE}/alerts?status=active`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.items) setAlerts(data.items);
      })
      .catch(() => undefined);

    fetch(`${API_BASE}/vehicles/live?limit=250`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.items?.length) {
          setVehicles(data.items);
          setLastFeedTs(data.items[0]?.feed_ts ?? null);
          setStreamStatus('snapshot');
        }
      })
      .catch(() => undefined);

    let es: EventSource | null = null;
    try {
      es = new EventSource(`${API_BASE}/vehicles/stream?limit=250`);
      es.onmessage = (evt) => {
        try {
          const parsed = JSON.parse(evt.data);
          if (Array.isArray(parsed.items) && parsed.items.length) {
            setVehicles(parsed.items);
            setLastFeedTs(parsed.items[0]?.feed_ts ?? null);
            setStreamStatus('live');
          }
        } catch {
          // ignore malformed SSE frame
        }
      };
      es.onerror = () => setStreamStatus('snapshot');
    } catch {
      setStreamStatus('snapshot');
    }

    return () => {
      ctrl.abort();
      es?.close();
    };
  }, []);

  useEffect(() => {
    if (!mapReady || !mapRef.current || !geo) return;
    const filtered =
      modeFilter === 'All'
        ? geo
        : {
          ...geo,
          features: geo.features.filter((f) => f.properties.mode === modeFilter.toLowerCase()),
        };
    mapRef.current.getSource('mosaic-network')?.setData(filtered);
  }, [mapReady, geo, modeFilter]);

  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    mapRef.current.getSource('mosaic-vehicles')?.setData(toVehicleGeoJson(vehicles));
  }, [mapReady, vehicles]);

  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    mapRef.current.getSource('mosaic-alerts')?.setData(toAlertsGeoJson(alerts));
  }, [mapReady, alerts]);

  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    const map = mapRef.current;
    const isHighlighting = Boolean(selectedPlan?.legs?.length || trackedRoute);
    try {
      map.setPaintProperty('routes-bus', 'line-opacity', isHighlighting ? 0.16 : 0.75);
      map.setPaintProperty('routes-metro', 'line-opacity', isHighlighting ? 0.24 : 0.92);
      map.setPaintProperty('stops-layer', 'circle-opacity', isHighlighting ? 0.22 : 1.0);
    } catch {
      // ignore if style is reloading
    }
  }, [mapReady, selectedPlan, trackedRoute]);

  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    const map = mapRef.current;
    const planGeo = toPlanGeoJson(selectedPlan);
    map.getSource('mosaic-plan')?.setData(planGeo);

    const rawPath: [number, number][] = [];
    for (const leg of selectedPlan?.legs ?? []) {
      for (const c of leg.coordinates ?? []) {
        if (Array.isArray(c) && c.length >= 2 && Number.isFinite(c[0]) && Number.isFinite(c[1])) {
          rawPath.push([c[0], c[1]]);
        }
      }
    }
    const path = rawPath;

    if (path.length >= 2) {
      let minLon = path[0][0], maxLon = path[0][0], minLat = path[0][1], maxLat = path[0][1];
      for (const [lon, lat] of path) {
        if (lon < minLon) minLon = lon;
        if (lon > maxLon) maxLon = lon;
        if (lat < minLat) minLat = lat;
        if (lat > maxLat) maxLat = lat;
      }
      try {
        map.fitBounds([[minLon, minLat], [maxLon, maxLat]], { padding: 72, maxZoom: 14.2 });
      } catch {
        map.flyTo({ center: path[0], zoom: 12.6 });
      }
      setSideTab('Trip steps');

      // Loop traveler marker along the planned route path safely
      const setTraveler = (pt: [number, number]) => {
        map.getSource('mosaic-plan-traveler')?.setData({
          type: 'FeatureCollection',
          features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: pt }, properties: {} }],
        });
      };
      let raf = 0;
      const start = performance.now();
      const cycleMs = 8000;
      const tick = (now: number) => {
        const elapsed = Math.max(0, now - start);
        const t = (elapsed % cycleMs) / cycleMs;
        const scaled = t * (path.length - 1);
        const idx = Math.max(0, Math.min(path.length - 2, Math.floor(scaled)));
        const frac = Math.max(0, Math.min(1, scaled - idx));
        const a = path[idx];
        const b = path[idx + 1];
        if (a && b) {
          setTraveler([a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac]);
        }
        raf = window.requestAnimationFrame(tick);
      };
      raf = window.requestAnimationFrame(tick);
      return () => window.cancelAnimationFrame(raf);
    } else {
      map.getSource('mosaic-plan-traveler')?.setData({ type: 'FeatureCollection', features: [] });
    }
  }, [mapReady, selectedPlan]);

  useEffect(() => {
    if (!routeDropdownOpen && routeQuery.trim().length < 1) {
      setRouteHits([]);
      return;
    }
    const ctrl = new AbortController();
    fetch(`${API_BASE}/routes/search?q=${encodeURIComponent(routeQuery.trim())}&limit=10`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.items) setRouteHits(d.items);
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [routeQuery, routeDropdownOpen]);

  useEffect(() => {
    if (!trackedRouteId) {
      setTrackedRoute(null);
      if (mapReady && mapRef.current) {
        mapRef.current.getSource('mosaic-track')?.setData(toTrackedGeoJson(null));
      }
      return;
    }
    let active = true;
    const loadTrack = (flyOnFirst: boolean) => {
      fetch(`${API_BASE}/routes/${encodeURIComponent(trackedRouteId)}/track`)
        .then((r) => (r.ok ? r.json() : null))
        .then((data: TrackedRouteData | null) => {
          if (!active || !data) return;
          setTrackedRoute(data);
          setSideTab('Route tracker');
          if (data.live_buses.length && !data.live_buses.some((b) => b.vehicle_id === selectedLiveBusId)) {
            setSelectedLiveBusId(data.live_buses[0].vehicle_id);
          }
          if (flyOnFirst && mapRef.current) {
            if (data.live_buses.length) {
              mapRef.current.flyTo({ center: [data.live_buses[0].lon, data.live_buses[0].lat], zoom: 13.0 });
            } else if (data.stops.length) {
              const mid = data.stops[Math.floor(data.stops.length / 2)];
              mapRef.current.flyTo({ center: [mid.lon, mid.lat], zoom: 12.2 });
            }
          }
        })
        .catch(() => undefined);
    };
    loadTrack(true);
    const timer = window.setInterval(() => loadTrack(false), 6000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [trackedRouteId]);

  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    const map = mapRef.current;
    map.getSource('mosaic-track')?.setData(toTrackedGeoJson(trackedRoute));

    const ml = window.maplibregl;
    const liveMap = new Map(vehicles.map((v) => [v.vehicle_id, v]));
    const activeBuses = (trackedRoute?.live_buses ?? []).map((b) => {
      const fresh = liveMap.get(b.vehicle_id);
      return {
        ...b,
        lat: fresh?.lat ?? b.lat,
        lon: fresh?.lon ?? b.lon,
        speed_kmh: fresh?.speed_kmh ?? b.speed_kmh,
      };
    });

    const keepIds = new Set(activeBuses.map((b) => b.vehicle_id));
    for (const [vid, entry] of Object.entries(trackMarkersRef.current)) {
      if (!keepIds.has(vid)) {
        entry.marker.remove();
        delete trackMarkersRef.current[vid];
      }
    }

    if (!ml?.Marker) return;
    for (const b of activeBuses) {
      const isSel = b.vehicle_id === (selectedLiveBusId ?? activeBuses[0]?.vehicle_id);
      const speedLabel = b.speed_kmh != null && b.speed_kmh > 0 ? ` · ${Math.round(b.speed_kmh)} km/h` : '';
      const existing = trackMarkersRef.current[b.vehicle_id];
      if (existing) {
        existing.marker.setLngLat([b.lon, b.lat]);
        existing.el.className = isSel ? 'live-bus-marker selected' : 'live-bus-marker';
        const span = existing.el.querySelector('span');
        if (span) span.textContent = `${b.vehicle_id}${speedLabel}`;
      } else {
        const el = document.createElement('button');
        el.type = 'button';
        el.className = isSel ? 'live-bus-marker selected' : 'live-bus-marker';
        el.setAttribute('aria-label', `Live bus ${b.vehicle_id}`);
        el.innerHTML =
          '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
          '<path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/><path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/>' +
          '<circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/></svg><span></span>';
        const span = el.querySelector('span');
        if (span) span.textContent = `${b.vehicle_id}${speedLabel}`;
        el.onclick = () => {
          setSelectedLiveBusId(b.vehicle_id);
          map.flyTo({ center: [b.lon, b.lat], zoom: 14.4 });
        };
        const marker = new ml.Marker({ element: el }).setLngLat([b.lon, b.lat]).addTo(map);
        trackMarkersRef.current[b.vehicle_id] = { marker, el };
      }
    }
  }, [mapReady, trackedRoute, vehicles, selectedLiveBusId]);

  useEffect(() => {
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchHits([]);
      return;
    }
    const ctrl = new AbortController();
    fetch(`${API_BASE}/stops/search?q=${encodeURIComponent(q)}&limit=6`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.items) setSearchHits(d.items);
      })
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [searchQuery]);

  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    const map = mapRef.current;
    const toggle = (layerId: string, visible: boolean) => {
      if (map.getLayer(layerId)) map.setLayoutProperty(layerId, 'visibility', visible ? 'visible' : 'none');
    };
    toggle('routes-bus', layers.includes('Routes') && modeFilter !== 'Metro');
    toggle('routes-metro', layers.includes('Routes') && modeFilter !== 'Bus');
    toggle('stops-layer', layers.includes('Stops'));
    toggle('vehicles-layer', layers.includes('Vehicles') && modeFilter !== 'Metro');
    toggle('alerts-layer', layers.includes('Alerts'));
  }, [mapReady, layers, modeFilter]);

  const hasSidePanel = Boolean(selectedPlan?.legs?.length || trackedRoute);
  const activeTab =
    selectedPlan?.legs?.length && trackedRoute
      ? sideTab
      : trackedRoute
        ? 'Route tracker'
        : 'Trip steps';
  const activeBus =
    trackedRoute?.live_buses.find((b) => b.vehicle_id === selectedLiveBusId) ?? trackedRoute?.live_buses[0] ?? null;

  return (
    <div className={hasSidePanel ? 'atlas-stage has-side' : 'atlas-stage'}>
      <section className="atlas" aria-label="Delhi map">
        <div className="atlas-map-viewport">
          <div ref={containerRef} className="maplibre-host" />
          {mapError && (
            <div className="map-fallback-note">
              Map tiles could not load — check <Link href="/coverage">Data &amp; coverage</Link>.
            </div>
          )}

          <div className="atlas-right-stack">
            <details className="map-layers">
              <summary>
                <Layers size={16} /> Map layers
              </summary>
              {['Routes', 'Stops', 'Vehicles', 'Alerts'].map((layer) => (
                <label key={layer}>
                  <input type="checkbox" checked={layers.includes(layer)} onChange={() => onToggleLayer(layer)} />
                  {layer}
                </label>
              ))}
              <small>
                Navy: Metro / trip · Blue: Bus · Yellow: Moving bus · Coral: Slow bus (&lt;6 km/h)
                <br />
                {lastFeedTs ? `Updated ${new Date(lastFeedTs).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' })}` : 'Waiting for feed'}
              </small>
            </details>

            {selected && (
              <aside className="map-inspector" aria-label="Selected map item">
                <div className="chip-row">
                  <SourceTag source={selected.source} />
                  <strong>{selected.title}</strong>
                  <button type="button" className="swap" aria-label="Close details" onClick={() => setSelected(null)}>
                    <X size={15} />
                  </button>
                </div>
                <small>{selected.subtitle}</small>
                <p>{selected.detail}</p>
                {selected.kind === 'stop' && selected.stopName && (
                  <div className="chip-row">
                    <button
                      type="button"
                      className="v3-secondary"
                      onClick={() => {
                        update({
                          from: selected.stopName!,
                          fromId: selected.stopId || '',
                          fromLatLon: selected.lat != null && selected.lon != null ? [selected.lat, selected.lon] : null,
                        });
                        router.push('/plan');
                      }}
                    >
                      Start trip here
                    </button>
                    <button
                      type="button"
                      className="v3-secondary"
                      onClick={() => {
                        update({
                          to: selected.stopName!,
                          toId: selected.stopId || '',
                          toLatLon: selected.lat != null && selected.lon != null ? [selected.lat, selected.lon] : null,
                        });
                        router.push('/plan');
                      }}
                    >
                      End trip here
                    </button>
                  </div>
                )}
                {selected.kind === 'bus' && (
                  <div className="chip-row">
                    {selected.routeId && selected.routeId !== 'Unknown' && (
                      <button
                        type="button"
                        className="v3-primary"
                        onClick={() => {
                          setTrackedRouteId(selected.routeId!);
                          if (selected.vehicleId) setSelectedLiveBusId(selected.vehicleId);
                          if (selected.lat != null && selected.lon != null) {
                            mapRef.current?.flyTo({ center: [selected.lon, selected.lat], zoom: 14.0 });
                          }
                          setRouteQuery(`Bus ${selected.routeId}`);
                          setRouteDropdownOpen(false);
                          setSelected(null);
                        }}
                      >
                        Track Bus {selected.routeId} live
                      </button>
                    )}
                    <Link
                      className="text-link"
                      href={
                        selected.routeId && selected.routeId !== 'Unknown'
                          ? `/reliability?route=${encodeURIComponent(selected.routeId)}`
                          : '/reliability'
                      }
                    >
                      Check reliability <ArrowRight size={14} />
                    </Link>
                  </div>
                )}
                {selected.kind === 'alert' && (
                  <Link className="text-link" href="/alerts">
                    View closures &amp; alternatives <ArrowRight size={14} />
                  </Link>
                )}
              </aside>
            )}
          </div>

          <div className="atlas-tools">
            <span>
              <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a> ·{' '}
              <a href="https://openfreemap.org/" target="_blank" rel="noreferrer">OpenFreeMap</a>
            </span>
          </div>
        </div>

        <div className={dockCollapsed ? 'map-dock collapsed' : 'map-dock'}>
          <div className="map-dock-header">
            <span className="kicker">
              <MapPin size={14} /> Delhi Network
            </span>
            <button
              type="button"
              className="map-dock-toggle"
              aria-expanded={!dockCollapsed}
              aria-label={dockCollapsed ? 'Expand Delhi search and tracking panel' : 'Retract Delhi search and tracking panel'}
              onClick={() => setDockCollapsed((v) => !v)}
            >
              {dockCollapsed ? (
                <>
                  Search &amp; track <ChevronDown size={15} />
                </>
              ) : (
                <>
                  Hide <ChevronUp size={15} />
                </>
              )}
            </button>
          </div>
          {dockCollapsed ? (
            <div className="chip-row map-dock-summary">
              <SourceTag source="Observed" />
              <small>
                {vehicles.length} live buses · {alerts.length} {alerts.length === 1 ? 'alert' : 'alerts'} · {streamStatus === 'live' ? 'Live' : 'Last saved'}
              </small>
            </div>
          ) : (
            <>
              <h2>Delhi</h2>
              <p>Search a stop or pick a bus route / Metro line below to track it live with next-stop estimates.</p>
              <div className="chip-row">
                <SourceTag source="Observed" />
                <small>
                  {vehicles.length} live buses · {alerts.length} {alerts.length === 1 ? 'alert' : 'alerts'} · {streamStatus === 'live' ? 'Live' : 'Last saved'}
                </small>
              </div>
              <Tabs label="Transit mode filter" options={['All', 'Metro', 'Bus']} value={modeFilter} change={setModeFilter} />
              <div className="map-search">
                <input
                  type="search"
                  value={searchQuery}
                  placeholder="Jump to a stop, Metro station, or area…"
                  aria-label="Quick map search"
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
                {searchHits.length > 0 && (
                  <ul className="suggest-list" role="listbox" aria-label="Map jump results">
                    {searchHits.map((h) => (
                      <li key={`${h.mode}:${h.stop_id}`}>
                        <button
                          type="button"
                          onClick={() => {
                            mapRef.current?.flyTo({ center: [h.lon, h.lat], zoom: 14.2 });
                            setSelected({
                              kind: 'stop',
                              title: h.stop_name,
                              subtitle: h.mode === 'metro' ? 'Delhi Metro station' : h.mode === 'place' ? 'Delhi neighborhood / landmark' : 'Delhi bus stop',
                              detail: 'Centered on the map. Use this spot as your journey start or destination.',
                              source: 'Scheduled',
                              stopId: h.mode === 'place' ? undefined : `${h.mode}:${h.stop_id}`,
                              stopName: h.stop_name,
                              lat: h.lat,
                              lon: h.lon,
                            });
                            setSearchHits([]);
                            setSearchQuery(h.stop_name);
                          }}
                        >
                          <span>{h.stop_name}</span>
                          <small>{h.mode === 'place' ? 'area' : h.mode}</small>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="map-search">
                <input
                  type="search"
                  value={routeQuery}
                  placeholder="Track bus # or Metro line (e.g. 295, Yellow)…"
                  aria-label="Select route number or public transport line"
                  onFocus={() => setRouteDropdownOpen(true)}
                  onChange={(e) => {
                    setRouteDropdownOpen(true);
                    setRouteQuery(e.target.value);
                  }}
                />
                {routeDropdownOpen && routeHits.length > 0 && (
                  <ul className="suggest-list" role="listbox" aria-label="Route and line results">
                    {routeHits.map((r) => (
                      <li key={r.route_id}>
                        <button
                          type="button"
                          onClick={() => {
                            setTrackedRouteId(r.route_id);
                            setRouteQuery(`${r.mode === 'metro' ? 'Metro' : 'Bus'} ${r.short_name}`);
                            setRouteDropdownOpen(false);
                          }}
                        >
                          <span>
                            {r.mode === 'metro' ? `Metro ${r.short_name}` : `Bus ${r.short_name}`}
                            {r.long_name ? ` · ${r.long_name.slice(0, 26)}` : ''}
                          </span>
                          <small>{r.live_buses > 0 ? `${r.live_buses} live` : `${r.stop_count} stops`}</small>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="chip-row">
                <Link className="v3-primary" href="/plan">
                  Plan a journey <ArrowRight size={16} />
                </Link>
                {trackedRoute && (
                  <button
                    type="button"
                    className="v3-secondary"
                    onClick={() => {
                      setTrackedRouteId(null);
                      setTrackedRoute(null);
                      setRouteQuery('');
                    }}
                  >
                    Stop tracking
                  </button>
                )}
                {selectedPlan?.legs?.length ? (
                  <button type="button" className="v3-secondary" onClick={() => update({ selectedPlan: null })}>
                    Hide trip
                  </button>
                ) : null}
              </div>
            </>
          )}
        </div>
      </section>

      {hasSidePanel && (
        <aside className="map-side-panel" aria-label="Trip steps and live route details">
          {selectedPlan?.legs?.length && trackedRoute ? (
            <Tabs
              label="Side panel view"
              options={['Trip steps', 'Route tracker']}
              value={activeTab}
              change={(v) => setSideTab(v as 'Trip steps' | 'Route tracker')}
            />
          ) : null}

          {activeTab === 'Trip steps' && selectedPlan?.legs?.length ? (
            <>
              <div className="chip-row">
                <Route size={18} />
                <h3>Your trip steps</h3>
              </div>
              <p>
                <small>
                  Usually {fmtMin(selectedPlan.p50_s)} (could take {fmtMin(selectedPlan.p10_s)}–{fmtMin(selectedPlan.p90_s)})
                  {selectedPlan.walk_m != null ? ` · ${Math.round(selectedPlan.walk_m)} m walk` : ''}
                  {selectedPlan.est_fare_inr ? ` · ~₹${selectedPlan.est_fare_inr} est. fare` : ''}
                  {selectedPlan.overall_success_prob != null
                    ? ` · ${Math.round(selectedPlan.overall_success_prob * 100)}% safe connection`
                    : ''}
                </small>
              </p>
              <TripTravelFigure plan={selectedPlan} />
              {selectedPlan.legs.map((leg, i) => (
                <div key={i} className={i === 0 ? 'step-card active' : 'step-card'}>
                  <div className="chip-row">
                    <strong>
                      Step {i + 1}:{' '}
                      {leg.mode === 'walk'
                        ? 'Walk'
                        : leg.mode === 'drive'
                          ? 'Personal vehicle'
                          : leg.mode === 'metro'
                            ? 'Metro'
                            : 'Bus'}{' '}
                      {leg.route_name}
                    </strong>
                    <SourceTag
                      source={
                        leg.live_data
                          ? 'Predicted'
                          : leg.mode === 'walk' || leg.mode === 'drive'
                            ? 'Estimated'
                            : 'Scheduled'
                      }
                    />
                  </div>
                  <p>
                    {leg.from_stop_name} → {leg.to_stop_name}
                    {leg.stops_count ? ` (${leg.stops_count} stops)` : ''}
                  </p>
                  <small>
                    Usually {fmtMin(leg.p50_s)} ({fmtMin(leg.p10_s)}–{fmtMin(leg.p90_s)})
                    {leg.est_fare_inr ? ` · ~₹${leg.est_fare_inr}` : ''}
                    {leg.accessibility_note ? ` · ${leg.accessibility_note}` : ''}
                  </small>
                  {leg.stops && leg.stops.length > 0 && (
                    <details>
                      <summary>Stops along this step ({leg.stops.length})</summary>
                      <ul className="stop-timeline">
                        {leg.stops.map((st, sIdx) => (
                          <li key={`${st.stop_id}:${sIdx}`}>
                            <button
                              type="button"
                              onClick={() => mapRef.current?.flyTo({ center: [st.lon, st.lat], zoom: 14.5 })}
                            >
                              <span>
                                {sIdx + 1}. {st.stop_name}
                              </span>
                              <small>{sIdx === 0 ? 'Board' : sIdx === leg.stops!.length - 1 ? 'Get off' : 'Stop'}</small>
                            </button>
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                  {leg.coordinates?.length ? (
                    <button
                      type="button"
                      className="v3-secondary"
                      onClick={() => mapRef.current?.flyTo({ center: leg.coordinates![0], zoom: 13.6 })}
                    >
                      <Navigation size={13} /> Focus leg on map
                    </button>
                  ) : null}
                </div>
              ))}
              <div className="chip-row">
                <Link className="v3-primary" href="/itinerary">
                  Full itinerary <ArrowRight size={14} />
                </Link>
                <button type="button" className="v3-secondary" onClick={() => update({ selectedPlan: null })}>
                  Clear trip
                </button>
              </div>
            </>
          ) : null}

          {activeTab === 'Route tracker' && trackedRoute ? (
            <>
              <div className="chip-row">
                <Bus size={18} />
                <h3>
                  {trackedRoute.mode === 'metro' ? `Metro ${trackedRoute.short_name}` : `Bus ${trackedRoute.short_name}`}
                </h3>
                <SourceTag
                  source={
                    trackedRoute.source_type === 'observed'
                      ? 'Observed'
                      : trackedRoute.source_type === 'predicted'
                        ? 'Predicted'
                        : 'Scheduled'
                  }
                />
              </div>
              {trackedRoute.long_name && <small>{trackedRoute.long_name}</small>}
              <p>{trackedRoute.live_note}</p>
              <div className="chip-row">
                <button
                  type="button"
                  className="v3-secondary"
                  onClick={() => {
                    const url = `${window.location.origin}/map?track=${encodeURIComponent(trackedRoute.route_id)}`;
                    void navigator.clipboard?.writeText(url);
                    setCopiedTrack(true);
                    window.setTimeout(() => setCopiedTrack(false), 2000);
                  }}
                >
                  {copiedTrack ? 'Route link copied!' : 'Copy share link'}
                </button>
              </div>
              <RouteProgressFigure
                tracked={trackedRoute}
                activeBusId={activeBus?.vehicle_id ?? null}
                onSelectBus={(b) => {
                  setSelectedLiveBusId(b.vehicle_id);
                  mapRef.current?.flyTo({ center: [b.lon, b.lat], zoom: 14.4 });
                }}
              />
              <div className="step-card">
                <small>
                  Runs roughly every <strong>{fmtMin(trackedRoute.scheduled_headway_s)}</strong> · Full line takes ~
                  <strong>{fmtMin(trackedRoute.total_duration_s.p50)}</strong> (range {fmtMin(trackedRoute.total_duration_s.p10)}–
                  {fmtMin(trackedRoute.total_duration_s.p90)})
                </small>
                {trackedRoute.reliability?.bunching_rate != null && (
                  <small>
                    Observed back-to-back bunching: {Math.round(trackedRoute.reliability.bunching_rate * 100)}%
                  </small>
                )}
              </div>

              {trackedRoute.live_buses.length > 0 && (
                <>
                  <strong>Active buses on route ({trackedRoute.live_buses.length})</strong>
                  <div className="bus-pill-row">
                    {trackedRoute.live_buses.map((b) => (
                      <button
                        key={b.vehicle_id}
                        type="button"
                        className="bus-pill"
                        aria-pressed={activeBus?.vehicle_id === b.vehicle_id}
                        onClick={() => {
                          setSelectedLiveBusId(b.vehicle_id);
                          mapRef.current?.flyTo({ center: [b.lon, b.lat], zoom: 14.4 });
                        }}
                      >
                        {b.vehicle_id}
                        {b.speed_kmh != null ? ` · ${b.speed_kmh.toFixed(0)} km/h` : ''}
                      </button>
                    ))}
                  </div>
                  {activeBus && (
                    <div className="step-card active">
                      <div className="chip-row">
                        <strong>Bus {activeBus.vehicle_id}</strong>
                        <SourceTag source={trackedRoute.has_live_model ? 'Predicted' : 'Estimated'} />
                      </div>
                      <small>
                        Near {activeBus.nearest_stop_name || 'corridor'}
                        {activeBus.speed_kmh != null ? ` · ~${activeBus.speed_kmh.toFixed(1)} km/h` : ''}
                        {compassLabel(activeBus.bearing_deg) ? ` heading ${compassLabel(activeBus.bearing_deg)}` : ''}
                      </small>
                      {activeBus.upcoming_stops.length > 0 && (
                        <>
                          <strong>Next stops &amp; arrival estimates</strong>
                          <ul className="stop-timeline">
                            {activeBus.upcoming_stops.map((u) => (
                              <li key={`${u.seq}:${u.stop_id}`}>
                                <button
                                  type="button"
                                  onClick={() => {
                                    const st = trackedRoute.stops.find((s) => s.stop_id === u.stop_id);
                                    if (st) mapRef.current?.flyTo({ center: [st.lon, st.lat], zoom: 14.5 });
                                  }}
                                >
                                  <span>
                                    #{u.seq} {u.stop_name}
                                  </span>
                                  <small>
                                    in {fmtMin(u.eta_s)} ({u.eta_ist})
                                  </small>
                                </button>
                              </li>
                            ))}
                          </ul>
                        </>
                      )}
                    </div>
                  )}
                </>
              )}

              <strong>All stops on route ({trackedRoute.stops.length})</strong>
              <ul className="stop-timeline" aria-label="Ordered stops on selected route">
                {trackedRoute.stops.map((s) => (
                  <li key={`${s.seq}:${s.stop_id}`}>
                    <button
                      type="button"
                      onClick={() => mapRef.current?.flyTo({ center: [s.lon, s.lat], zoom: 14.5 })}
                    >
                      <span>
                        {s.seq}. {s.stop_name}
                        {s.has_lift ? ' (Lift)' : ''}
                      </span>
                      <small>{s.seq === 1 ? 'Start' : `+${fmtMin(s.cum_p50_s)}`}</small>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </aside>
      )}
    </div>
  );
}
