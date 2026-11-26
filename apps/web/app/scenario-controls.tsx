import { useEffect, useLayoutEffect, useRef, type CSSProperties } from 'react';
import { GitBranch } from 'lucide-react';

const templates = [
  ['demand_surge', 'Demand surge'],
  ['road_closure', 'Road closure'],
  ['fleet_shortage', 'Fleet shortage'],
];

export function TemplatePicker({value, select}: {value:string; select:(id:string, label:string)=>void}) {
  const row = useRef<HTMLDivElement>(null);
  const lens = useRef<HTMLSpanElement>(null);
  const animation = useRef<Animation | null>(null);
  useLayoutEffect(() => {
    const group = row.current!;
    const element = lens.current!;
    const button = group.querySelector<HTMLButtonElement>('button[aria-pressed=true]')!;
    function place(animate: boolean) {
      const old = element.getBoundingClientRect();
      animation.current?.cancel();
      Object.assign(element.style, {left:button.offsetLeft+'px', top:button.offsetTop+'px',
        width:button.offsetWidth+'px', height:button.offsetHeight+'px'});
      const next = element.getBoundingClientRect();
      if (animate && old.width && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
        animation.current = element.animate([
          {transform:`translate(${old.left-next.left}px,${old.top-next.top}px) scaleX(${old.width/next.width})`},
          {transform:'translate(0,0) scaleX(1)'}
        ], {duration:260, easing:'cubic-bezier(.22,1,.36,1)'});
      }
    }
    place(true);
    let width = group.clientWidth, itemWidth = button.offsetWidth;
    const observer = new ResizeObserver(() => {
      if (width !== group.clientWidth || itemWidth !== button.offsetWidth) {
        width = group.clientWidth; itemWidth = button.offsetWidth; place(false);
      }
    });
    observer.observe(group); observer.observe(button);
    return () => observer.disconnect();
  }, [value]);
  return <div ref={row} className="template-row template-picker">
    <span ref={lens} className="template-lens" aria-hidden="true"/>
    {templates.map(([id,label])=><button key={id} className="template" aria-pressed={id===value}
      onClick={()=>select(id,label)}><GitBranch size={18}/>{label}</button>)}
  </div>;
}

export function MultiplierSlider({value, change}: {value:number; change:(value:number)=>void}) {
  const bubble = useRef<HTMLSpanElement>(null);
  const last = useRef<{x:number; time:number} | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const progress = (value-1)/4;
  function settle() {
    clearTimeout(timer.current);
    bubble.current?.style.setProperty('--lean','0deg');
  }
  useEffect(()=>()=>clearTimeout(timer.current),[]);
  return <label>Disruption multiplier
    <span className="multiplier-control" style={{'--range-progress':progress*100+'%'} as CSSProperties}>
      <span className="multiplier-bubble" aria-hidden="true" ref={bubble}
        style={{left:`calc(${progress*100}% + ${(0.5-progress)*23}px)`}}>{value.toFixed(1)}×</span>
      <input type="range" min={1} max={5} step={.1} value={value} aria-label="Disruption multiplier"
        aria-valuetext={value.toFixed(1)+' times'} onChange={e=>change(+e.target.value)}
        onPointerDown={e=>{last.current={x:e.clientX,time:e.timeStamp};}}
        onPointerMove={e=>{
          if (!e.buttons || !last.current) return;
          const speed=(e.clientX-last.current.x)/Math.max(1,e.timeStamp-last.current.time);
          last.current={x:e.clientX,time:e.timeStamp};
          bubble.current?.style.setProperty('--lean',Math.max(-12,Math.min(12,speed*8))+'deg');
          clearTimeout(timer.current); timer.current=window.setTimeout(settle,90);
        }} onPointerUp={()=>{last.current=null;settle();}} onPointerCancel={()=>{last.current=null;settle();}}/>
    </span>
  </label>;
}
