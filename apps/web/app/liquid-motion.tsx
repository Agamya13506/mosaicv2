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
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    const target = { x: 0, y: 0, width: 0, height: 0 };
    const paint = () => {
      const s = state.current;
      indicator.style.transform = `translate3d(${s.x}px, ${s.y}px, 0)`;
      indicator.style.width = `${s.width}px`;
      indicator.style.height = `${s.height}px`;
      // Surface tension stretches the lens along its velocity.
      const stretchX = Math.min(Math.abs(s.vx) / 3200, .35);
      const stretchY = Math.min(Math.abs(s.vy) / 3200, .35);
      indicator.style.transform += ` scale(${1 + stretchX*.35 - stretchY*.18},${1 + stretchY*.35 - stretchX*.18})`;
      if (sample.current) {
        const zoom = 1.14;
        const left = -s.x*zoom + s.width*(1-zoom)/2;
        const top = -s.y*zoom + s.height*(1-zoom)/2;
        sample.current.style.transform = `translate3d(${left}px,${top}px,0) scale(${zoom})`;
      }
      indicator.style.opacity = '1';
    };
    const measure = () => {
      const selected = element.querySelector<HTMLElement>('[aria-current="page"]');
      if (!selected) return;
      const n = element.getBoundingClientRect(), r = selected.getBoundingClientRect();
      const buttons = element.querySelectorAll<HTMLElement>('button.nav-item');
      buttons.forEach((button,index) => {
        const copy = sample.current?.children[index] as HTMLElement | undefined;
        if (!copy) return;
        const box = button.getBoundingClientRect();
        Object.assign(copy.style, {left:box.left-n.left+'px',top:box.top-n.top+'px',width:box.width+'px',height:box.height+'px'});
      });
      Object.assign(target, { x: r.left - n.left, y: r.top - n.top, width: r.width, height: r.height });
      cancelAnimationFrame(frame);
      if (!state.current.ready || preference.matches) {
        Object.assign(state.current, target, { vx: 0, vy: 0, vw: 0, vh: 0, ready: true });
        paint(); return;
      }
      let last = performance.now();
      const step = (now: number) => {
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
    measure();
    const observer = new ResizeObserver(measure); observer.observe(element);
    preference.addEventListener('change', measure);
    return () => { cancelAnimationFrame(frame); observer.disconnect(); preference.removeEventListener('change', measure); };
  }, [active]);
  function highlight(e: React.PointerEvent<HTMLElement>) {
    if (!lens.current || e.pointerType==='touch') return;
    const rect=lens.current.getBoundingClientRect();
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
    const from = current ? { opacity: current.opacity, transform: current.transform } : { opacity: '0', transform: 'translateY(4px)' };
    animation.current?.cancel();
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    animation.current = node.animate([from, { opacity: '1', transform: 'translateY(0)' }], { duration: 180, easing: 'cubic-bezier(.22,1,.36,1)' });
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
