'use client';

import { useEffect, useId, useRef } from 'react';

type RimPoint = { x:number; y:number; nx:number; ny:number };

export function HeroRim() {
  const svg = useRef<SVGSVGElement>(null);
  const id = useId().replace(/:/g,'');
  useEffect(() => {
    const root = svg.current!;
    const host = root.parentElement!;
    const guide = root.querySelector('rect')!;
    const outline = root.querySelector('path')!;
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    let points:RimPoint[] = [];
    let heights = new Float32Array(), speeds = new Float32Array();
    let frame = 0, last = 0, phase = 0, visible = false;

    function draw() {
      const d = points.map(({x,y,nx,ny},i)=>{
        const angle = i/points.length * Math.PI*2;
        const swell = motion.matches ? 0 :
          2.4*Math.sin(4*angle-phase) + 1.3*Math.sin(7*angle+phase*.73);
        const h = swell + heights[i];
        return (i?'L':'M')+(x+nx*h).toFixed(2)+' '+(y+ny*h).toFixed(2);
      }).join(' ');
      outline.setAttribute('d',d+'Z');
    }
    function tick(now:number) {
      frame=requestAnimationFrame(tick);
      if(last && now-last<32) return;
      const dt=Math.min((now-last)/1000,.04);
      last=now;phase+=dt*1.25;
      // Neighbour coupling carries disturbances around the closed perimeter.
      // Damping and a restoring force settle displacement after the pointer leaves.
      const n=points.length;
      for(let i=0;i<n;i++){
        const curvature=heights[(i+n-1)%n]+heights[(i+1)%n]-2*heights[i];
        speeds[i]+=(280*curvature-7*heights[i]-3.6*speeds[i])*dt;
      }
      for(let i=0;i<n;i++) heights[i]+=speeds[i]*dt;
      draw();
    }
    function sync(){
      cancelAnimationFrame(frame);last=0;
      if(!points.length)return;
      if(motion.matches){heights.fill(0);speeds.fill(0);}
      draw();
      if(visible&&!document.hidden&&!motion.matches) frame=requestAnimationFrame(tick);
    }
    function measure(){
      const {width,height}=root.getBoundingClientRect();
      if(width<16||height<16)return;
      const radius=parseFloat(getComputedStyle(host).borderTopLeftRadius);
      guide.setAttribute('width',String(width-12));guide.setAttribute('height',String(height-12));
      guide.setAttribute('rx',String(radius));
      const length=guide.getTotalLength(), n=Math.ceil(length/8);
      points=Array.from({length:n},(_,i)=>{
        const distance=length*i/n, p=guide.getPointAtLength(distance);
        const ahead=guide.getPointAtLength((distance+1)%length);
        const dx=ahead.x-p.x,dy=ahead.y-p.y, norm=Math.hypot(dx,dy)||1;
        return {x:p.x,y:p.y,nx:dy/norm,ny:-dx/norm};
      });
      heights=new Float32Array(n);speeds=new Float32Array(n);
      host.dataset.fluid='ready';sync();
    }
    const touchRing=root.querySelector<SVGCircleElement>('.touch-ring')!;
    const ringOrigin=touchRing.parentElement!;
    const drop=host.querySelector<HTMLElement>('.drop-well');
    let ripple:Animation | undefined;
    let previous:{x:number;y:number} | null=null;
    function release(){
      previous=null;
      drop?.style.removeProperty('--touch-x');
      drop?.style.removeProperty('--touch-y');
    }
    function disturb(event:PointerEvent){
      if(motion.matches || !visible || !points.length)return;
      const rect=root.getBoundingClientRect();
      const x=event.clientX-rect.left, y=event.clientY-rect.top;
      const pressed=event.type==='pointerdown';
      const travel=previous ? Math.hypot(x-previous.x,y-previous.y) : 0;
      previous={x,y};
      if(pressed){
        ripple?.cancel();
        ringOrigin.setAttribute('transform',`translate(${x} ${y})`);
        ripple=touchRing.animate([
          {transform:'scale(0.15)',opacity:.58},
          {transform:'scale(2.8)',opacity:0}
        ],{duration:620,easing:'cubic-bezier(.2,.65,.3,1)'});
      }
      drop?.style.setProperty('--touch-x',((x/rect.width-.5)*16)+'px');
      drop?.style.setProperty('--touch-y',((y/rect.height-.5)*12)+'px');
      // Transfer contact to the nearest rim node and its neighbours. Interior
      // taps push less strongly than contact at the boundary.
      let nearest=0, distance=Infinity;
      points.forEach((p,i)=>{
        const gap=Math.hypot(x-p.x,y-p.y);
        if(gap<distance){distance=gap;nearest=i;}
      });
      const force=(pressed ? 75+40*event.pressure : Math.min(22,travel*1.5))/(1+distance/170);
      for(let offset=-10;offset<=10;offset++){
        const i=(nearest+offset+points.length)%points.length;
        speeds[i]=Math.min(105,speeds[i]+force*Math.exp(-offset*offset/24));
      }
    }
    const size=new ResizeObserver(measure);size.observe(root);
    const visibility=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;sync()});
    visibility.observe(host);measure();
    host.addEventListener('pointermove',disturb);host.addEventListener('pointerdown',disturb);
    for(const event of ['pointerup','pointercancel','pointerleave']) host.addEventListener(event,release);
    document.addEventListener('visibilitychange',sync);motion.addEventListener('change',sync);
    return ()=>{
      size.disconnect();visibility.disconnect();cancelAnimationFrame(frame);
      host.removeEventListener('pointermove',disturb);host.removeEventListener('pointerdown',disturb);
      document.removeEventListener('visibilitychange',sync);motion.removeEventListener('change',sync);
      for(const event of ['pointerup','pointercancel','pointerleave']) host.removeEventListener(event,release);
      ripple?.cancel();release();delete host.dataset.fluid;
    };
  },[]);
  return <svg ref={svg} className="hero-rim" aria-hidden="true">
    <defs>
      <rect x="6" y="6"/>
      <linearGradient id={id+'-body'} x2="1" y2=".18" gradientUnits="objectBoundingBox">
        <stop stopColor="#19384e" stopOpacity=".96"/><stop offset=".5" stopColor="#254e68" stopOpacity=".91"/>
        <stop offset="1" stopColor="#608ba2" stopOpacity=".75"/>
      </linearGradient>
      <linearGradient id={id+'-lip'} x2=".6" y2="1">
        <stop stopColor="#fcffff" stopOpacity=".95"/><stop offset=".35" stopColor="#a6cadb" stopOpacity=".48"/>
        <stop offset=".75" stopColor="#7aa6be"/><stop offset="1" stopColor="#f4f7de"/>
      </linearGradient>
      <path id={id+'-shape'} pathLength={1000}/>
      <clipPath id={id+'-clip'}><use href={'#'+id+'-shape'}/></clipPath>
    </defs>
    <use href={'#'+id+'-shape'} fill={'url(#'+id+'-body)'} stroke="#88b3c7" strokeOpacity=".5" strokeWidth="6"/>
    <use href={'#'+id+'-shape'} fill="none" stroke={'url(#'+id+'-lip)'} strokeWidth="2.3"/>
    <g clipPath={'url(#'+id+'-clip)'}><g><circle className="touch-ring" r="56" fill="none" stroke="#dceeff" strokeWidth="1.5" vectorEffect="non-scaling-stroke" opacity="0"/></g></g>
    <use className="rim-glint"  href={'#'+id+'-shape'} fill="none" stroke="#fff8dc" strokeOpacity=".66" strokeLinecap="round" strokeWidth="2" strokeDasharray="18 6 2 974"/>
  </svg>;
}
