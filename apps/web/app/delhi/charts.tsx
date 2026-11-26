'use client';

import { SourceTag } from './parts';

export function UncertaintyBar({
  p10,
  p50,
  p90,
  maxScale,
  unit = 'min',
}: {
  p10: number;
  p50: number;
  p90: number;
  maxScale: number;
  unit?: string;
}) {
  const safeMax = Math.max(1, maxScale);
  const left = Math.max(0, Math.min(100, (p10 / safeMax) * 100));
  const width = Math.max(2, Math.min(100 - left, ((p90 - p10) / safeMax) * 100));
  const mid = Math.max(0, Math.min(100, (p50 / safeMax) * 100));

  return (
    <div className="range-bar-wrap" aria-label={`Usually takes ${p10.toFixed(1)} to ${p90.toFixed(1)} ${unit}, typical ${p50.toFixed(1)}`}>
      <div className="range-track">
        <div className="range-band" style={{ left: `${left}%`, width: `${width}%` }} />
        <div className="range-median" style={{ left: `${mid}%` }} />
      </div>
      <small>
        Fastest {p10.toFixed(1)} · <strong>Typical {p50.toFixed(1)}</strong> · Slowest {p90.toFixed(1)} {unit}
      </small>
    </div>
  );
}

export function CalibrationChart({
  bins,
}: {
  bins: Array<{ predicted_probability: number; observed_success_rate: number; n_samples: number }>;
}) {
  if (!bins.length) {
    return (
      <div className="chart-placeholder">
        <span>Waiting for enough past trips to test accuracy</span>
      </div>
    );
  }
  const size = 220;
  const pad = 28;
  const inner = size - pad * 2;
  const toX = (p: number) => pad + p * inner;
  const toY = (p: number) => size - pad - p * inner;
  const path = bins
    .map((b, i) => `${i === 0 ? 'M' : 'L'} ${toX(b.predicted_probability).toFixed(1)} ${toY(b.observed_success_rate).toFixed(1)}`)
    .join(' ');

  return (
    <figure className="v3-chart" aria-label="Prediction confidence check">
      <svg viewBox={`0 0 ${size} ${size}`} role="img">
        <line x1={pad} y1={size - pad} x2={size - pad} y2={size - pad} stroke="#7DA7D9" strokeWidth="1" />
        <line x1={pad} y1={pad} x2={pad} y2={size - pad} stroke="#7DA7D9" strokeWidth="1" />
        <line x1={pad} y1={size - pad} x2={size - pad} y2={pad} stroke="#7DA7D9" strokeDasharray="4 4" strokeWidth="1.2" />
        <path d={path} fill="none" stroke="#4A7BB8" strokeWidth="2.5" />
        {bins.map((b) => (
          <circle
            key={b.predicted_probability}
            cx={toX(b.predicted_probability)}
            cy={toY(b.observed_success_rate)}
            r="5"
            fill="#FFF7CC"
            stroke="#2F4860"
            strokeWidth="1.8"
          />
        ))}
        <text x={size / 2} y={size - 6} textAnchor="middle" fontSize="10" fill="#2F4860">
          Predicted on-time chance
        </text>
      </svg>
      <figcaption>
        <SourceTag source="Estimated" /> Real on-time rate vs predicted chance ({bins[0]?.n_samples ?? 0} trips checked)
      </figcaption>
    </figure>
  );
}

export function ScenarioBandChart({
  label,
  baseline,
  scenario,
  unit = 's',
}: {
  label: string;
  baseline: { p5: number; p50: number; p95: number };
  scenario: { p5: number; p50: number; p95: number };
  unit?: string;
}) {
  const maxVal = Math.max(1, baseline.p95, scenario.p95) * 1.1;
  return (
    <div className="band-compare">
      <div className="band-header">
        <strong>{label}</strong>
        <SourceTag source="Simulated" />
      </div>
      <div className="band-row">
        <span>Normal day</span>
        <UncertaintyBar p10={baseline.p5} p50={baseline.p50} p90={baseline.p95} maxScale={maxVal} unit={unit} />
      </div>
      <div className="band-row">
        <span>With change</span>
        <UncertaintyBar p10={scenario.p5} p50={scenario.p50} p90={scenario.p95} maxScale={maxVal} unit={unit} />
      </div>
    </div>
  );
}
