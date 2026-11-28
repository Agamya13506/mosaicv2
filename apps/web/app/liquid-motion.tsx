'use client';
import { Children, isValidElement, useEffect, useLayoutEffect, useRef, type ReactNode } from 'react';
import './nav-water.css';

/** Retarget a critically damped spring from its current position and velocity. */
export function LiquidNavigation({ active, children }: { active: string; children: ReactNode }) {
  const nav = useRef<HTMLElement>(null);
  const lens = useRef<HTMLDivElement>(null);
  const sample = useRef<HTMLDivElement>(null);
  const state = useRef({ x: 0, y: 0, width: 0, height: 0, vx: 0, vy: 0, vw: 0, vh: 0, ready: false });
  useLayoutEffect(() => {
    const element = nav.current, indicator = lens.current;
    if (!element || !indicator) return;
    let frame = 0;
    let resizeFrame = 0;
    let cancelled = false;
    let lastNavW = 0;
    let lastNavH = 0;
    let lastPaintedW = -1;
    let lastPaintedH = -1;
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    const target = { x: 0, y: 0, width: 0, height: 0 };
    const paint = () => {
      const s = state.current;
      // Surface tension stretches the lens along its velocity using compositor-only transforms.
      const stretchX = Math.min(Math.abs(s.vx) / 3200, .35);
      const stretchY = Math.min(Math.abs(s.vy) / 3200, .35);
      const sx = 1 + stretchX * .35 - stretchY * .18;
      const sy = 1 + stretchY * .35 - stretchX * .18;
      indicator.style.transform =
        Math.abs(sx - 1) > .001 || Math.abs(sy - 1) > .001
          ? `translate3d(${s.x}px, ${s.y}px, 0) scale(${sx}, ${sy})`
          : `translate3d(${s.x}px, ${s.y}px, 0)`;
      if (Math.abs(lastPaintedW - s.width) > .05) {
        indicator.style.width = `${s.width}px`;
        lastPaintedW = s.width;
      }
      if (Math.abs(lastPaintedH - s.height) > .05) {
        indicator.style.height = `${s.height}px`;
        lastPaintedH = s.height;
      }
      if (sample.current) {
        const zoom = 1.14;
        const left = -s.x*zoom + s.width*(1-zoom)/2;
        const top = -s.y*zoom + s.height*(1-zoom)/2;
        sample.current.style.transform = `translate3d(${left}px,${top}px,0) scale(${zoom})`;
      }
      indicator.style.opacity = '1';
    };
    const measure = (snap = false) => {
      if (cancelled) return;
      const selected = element.querySelector<HTMLElement>('[aria-current="page"]');
      if (!selected) return;
      const n = element.getBoundingClientRect(), r = selected.getBoundingClientRect();
      if (n.width === 0 || n.height === 0 || r.width === 0 || r.height === 0) return;
      lastNavW = n.width;
      lastNavH = n.height;
      const buttons = element.querySelectorAll<HTMLElement>('button.nav-item');
      buttons.forEach((button, index) => {
        const copy = sample.current?.children[index] as HTMLElement | undefined;
        if (!copy) return;
        const box = button.getBoundingClientRect();
        Object.assign(copy.style, {
          left: `${box.left - n.left - element.clientLeft}px`,
          top: `${box.top - n.top - element.clientTop}px`,
          width: `${box.width}px`,
          height: `${box.height}px`,
        });
      });
      Object.assign(target, {
        x: r.left - n.left - element.clientLeft,
        y: r.top - n.top - element.clientTop,
        width: r.width,
        height: r.height,
      });
      cancelAnimationFrame(frame);
      if (snap || !state.current.ready || preference.matches) {
        Object.assign(state.current, target, { vx: 0, vy: 0, vw: 0, vh: 0, ready: true });
        paint(); return;
      }
      let last = performance.now();
      const step = (now: number) => {
        if (cancelled) return;
        const dt = Math.min((now - last) / 1000, .032); last = now;
        const s = state.current;
        let moving = false;
        for (const [key, velocity] of [['x','vx'],['y','vy'],['width','vw'],['height','vh']] as const) {
          s[velocity] += ((target[key] - s[key]) * 280 - s[velocity] * 34) * dt;
          s[key] += s[velocity] * dt;
          if (Math.abs(target[key] - s[key]) > .05 || Math.abs(s[velocity]) > .05) moving = true;
        }
        paint();
        if (moving) frame = requestAnimationFrame(step);
        else { Object.assign(s, target, { vx: 0, vy: 0, vw: 0, vh: 0 }); paint(); }
      };
      frame = requestAnimationFrame(step);
    };
    const scheduleSnap = () => {
      cancelAnimationFrame(resizeFrame);
      resizeFrame = requestAnimationFrame(() => measure(true));
    };
    measure(false);
    const observer = new ResizeObserver((entries) => {
      const box = entries[0]?.contentRect;
      if (!state.current.ready || !box || Math.abs(box.width - lastNavW) > .5 || Math.abs(box.height - lastNavH) > .5) {
        scheduleSnap();
      }
    });
    observer.observe(element);
    const onPrefChange = () => measure(true);
    window.addEventListener('resize', scheduleSnap, { passive: true });
    window.addEventListener('orientationchange', scheduleSnap);
    preference.addEventListener('change', onPrefChange);
    void document.fonts?.ready.then(() => {
      if (!cancelled) scheduleSnap();
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      cancelAnimationFrame(resizeFrame);
      observer.disconnect();
      window.removeEventListener('resize', scheduleSnap);
      window.removeEventListener('orientationchange', scheduleSnap);
      preference.removeEventListener('change', onPrefChange);
    };
  }, [active]);
  function highlight(e: React.PointerEvent<HTMLElement>) {
    if (!lens.current || e.pointerType==='touch') return;
    const rect=lens.current.getBoundingClientRect();
    if (!rect.width) return;
    lens.current.style.setProperty('--shine-x', Math.max(15,Math.min(85,(e.clientX-rect.left)/rect.width*100))+'%');
  }
  return <nav onPointerMove={highlight} ref={nav} aria-label="Workspace" className="liquid-navigation">
    <svg width="0" height="0" aria-hidden="true" style={{position:'absolute'}}>
      <defs><filter id="contact-lens-refraction" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
        <feImage href="/lens-normals.png" width="100%" height="100%" preserveAspectRatio="none" result="curvature"/>
        <feDisplacementMap in="SourceGraphic" in2="curvature" scale="7" xChannelSelector="R" yChannelSelector="G"/>
      </filter></defs>
    </svg><div ref={lens} className="navigation-lens" aria-hidden="true">
    <div className="lens-optics"><div ref={sample} className="lens-sample">{Children.map(children,child =>
      isValidElement<{children:ReactNode}>(child) ? <div className="nav-item lens-copy">{child.props.children}</div> : null
    )}</div></div></div>{children}</nav>;
}

export function ViewTransition({ view, children }: { view: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const animation = useRef<Animation | null>(null);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    const current = animation.current?.playState === 'running' ? getComputedStyle(node) : null;
    const from = current ? { opacity: current.opacity, transform: current.transform } : { opacity: '0', transform: 'translate3d(0, 4px, 0)' };
    animation.current?.cancel();
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    animation.current = node.animate([from, { opacity: '1', transform: 'translate3d(0, 0, 0)' }], { duration: 180, easing: 'cubic-bezier(.22,1,.36,1)' });
  }, [view]);
  useEffect(() => {
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    const settle = () => { if (preference.matches) animation.current?.cancel(); };
    preference.addEventListener('change', settle);
    return () => { animation.current?.cancel(); preference.removeEventListener('change', settle); };
  }, []);
  return <div ref={ref} className="view-content">{children}</div>;
}

/** Turn infrastructure messages into useful product language before rendering. */
export function presentMessage(message: string): string {
  if (/api.?key|groq_api|credential|environment|server.side|backend|provider|groq|token|authorization/i.test(message))
    return 'Intelligence is temporarily unavailable. You can still explore your network and saved scenarios.';
  if (/failed to fetch|networkerror|fetch failed/i.test(message))
    return 'Your workspace is offline. Reconnect to load your network and scenarios.';
  return message;
}
