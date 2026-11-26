'use client';

import { useEffect, useRef, useState } from 'react';
import { entryRevealMs, waterEntryEvent } from './water-entry-motion';
import { Entry } from './entry';
import { api, type Dashboard } from './workspace-api';
import type Workspace from './workspace';

type Boot = { Workspace: typeof Workspace; dashboard: Promise<Dashboard> };

export default function Home() {
  const [boot, setBoot] = useState<Boot | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [entered, setEntered] = useState(false);
  useEffect(() => {
    let saved = '';
    try { saved = localStorage.getItem('mosaic-planner')?.trim() || ''; } catch {}
    setName(saved);
  }, []);
  function enter(value: string) {
    try { localStorage.setItem('mosaic-planner',value); } catch {}
    setName(value);
  }
  const pending = useRef<Promise<Dashboard> | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    const dashboard = pending.current ??= api<Dashboard>('/dashboard');
    // The workspace subscribes once its chunk arrives.
    void dashboard.catch(() => {});
    import('./workspace').then(module => {
      if (!active) return;
      setBoot({ Workspace: module.default, dashboard });
    }).catch(() => { if (active) { pending.current = null; setFailed(true); } });
    return () => { active = false; };
  }, [attempt]);

  const diving = Boolean(boot && name && !entered);
  useEffect(() => {
    if (!diving) return;
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    const finish = () => setEntered(true);
    if (preference.matches) { finish(); return; }
    window.dispatchEvent(new Event(waterEntryEvent));
    const timer = window.setTimeout(finish, entryRevealMs);
    const calm = () => { if (preference.matches) finish(); };
    preference.addEventListener('change', calm);
    return () => { clearTimeout(timer); preference.removeEventListener('change', calm); };
  }, [diving]);

  if (boot && name && entered) return <boot.Workspace planner={name} initialDashboard={boot.dashboard}/>;
  if (failed) return <main className="glass text-panel" role="alert"><h1>Workspace could not open.</h1><button className="button" onClick={() => {setFailed(false);setAttempt(value => value + 1);}}>Try again</button></main>;
  return <Entry diving={diving} askName={name === ''} onEnter={enter}/>;
}
