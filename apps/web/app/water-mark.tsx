'use client';

import { useEffect, useId, useRef, useState } from 'react';
import './water-mark.css';

const ribbon = 'M20 14.7C17.5 9.5 10.8 10.7 8.8 16.1C6.4 22.9 10.5 29 20 38C27 31 34.2 22.4 33.2 14.8C32.4 7.6 27 3 20.7 3C12.6 3 9.6 8.9 11.4 13.3C12.6 16.4 15.9 17.4 19.4 16.4C23.9 15.1 26 16.2 25.4 19C24.8 21.6 20.5 21.1 20.1 24.3';

export function WaterMark({ flowing = false, size = 32 }: { flowing?: boolean; size?: number }) {
  const id = useId();
  return <svg className="water-mark" width={size} height={size} viewBox="0 0 42 42" aria-hidden="true" focusable="false">
    <defs>
      <linearGradient id={id} x1="0" y1="0" x2="1" y2="1" gradientUnits="objectBoundingBox">
        <stop stopColor="var(--water-edge, #4574a6)" />
        <stop offset=".31" stopColor="var(--water-light, #a6d6f5)" />
        <stop offset=".58" stopColor="var(--water-edge, #4574a6)" />
        <stop offset="1" stopColor="var(--water-shadow, #284964)" />
      </linearGradient>
    </defs>
    <g fill="none" strokeLinecap="round" strokeLinejoin="round">
      <path d={ribbon} stroke={`url(#${id})`} strokeWidth="3.2" />
      {flowing && <path className="water-crest" d={ribbon} pathLength="100" stroke="#fffbe2" strokeWidth="1.65" strokeDasharray="18 82" />}
    </g>
    <path d="M20.3 26.3C19.8 27.3 18.3 28.2 18.3 29.5a1.9 1.9 0 0 0 3.8 0c0-1.1-1-2.1-1.8-3.2Z" fill={`url(#${id})`} />
  </svg>;
}

export function WaterLoader({ entry = false, label = 'Loading workspace' }: { entry?: boolean; label?: string }) {
  const [sweep, setSweep] = useState(false);
  const checked = useRef(false);
  useEffect(() => {
    if (!entry || checked.current) return;
    checked.current = true;
    try {
      if (sessionStorage.getItem('mosaic-water-entry')) return;
      sessionStorage.setItem('mosaic-water-entry', '1');
    } catch { /* The loader still works when tab storage is unavailable. */ }
    setSweep(true);
  }, [entry]);

  return <div className={entry ? 'water-loader water-entry' : 'water-loader'} role="status">
    {entry && sweep && <svg className="water-whirlpool" viewBox="-100 -100 200 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <g fill="none" strokeLinecap="round">
        <path d="M-126 74C-97 164 105 115 98 14C93-59-22-78-49-21C-69 23-11 63 24 36C49 17 31-16 9-13C-5-11-9 3 0 6" stroke="#f4fbff" strokeWidth="3.2" />
        <path d="M122-90C66-142-95-117-99-16C-102 62 14 84 47 33C75-8 29-54-10-42C-45-31-46 4-24 14C-13 20 2 16 4 8" stroke="#527ba4" strokeWidth="5" />
      </g>
    </svg>}
    <WaterMark flowing size={entry ? 76 : 44} />
    <span>{label}</span>
  </div>;
}
