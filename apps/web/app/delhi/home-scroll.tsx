'use client';
import { useEffect,useRef,type ReactNode } from 'react';

export function HomeScroll({children}:{children:ReactNode}){
  const home=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const motion=matchMedia('(prefers-reduced-motion: reduce)');
    const played=new Set<Element>();
    const running=new Set<Animation>();
    const observer=new IntersectionObserver(entries=>{
      for(const entry of entries){
        if(!entry.isIntersecting || motion.matches || played.has(entry.target))continue;
        played.add(entry.target);
        observer.unobserve(entry.target);
        const animation=entry.target.animate([
          {opacity:.68,transform:'translateY(16px)'},
          {opacity:1,transform:'translateY(0)'}
        ],{duration:460,easing:'cubic-bezier(.22,1,.36,1)'});
        running.add(animation);
        animation.onfinish=()=>running.delete(animation);
      }
    },{threshold:.08});
    const sync=()=>{
      observer.disconnect();
      for(const animation of running)animation.cancel();
      running.clear();
      if(!motion.matches)home.current?.querySelectorAll('[data-home-reveal]').forEach(el=>{
        if(!played.has(el))observer.observe(el);
      });
    };
    sync();motion.addEventListener('change',sync);
    return ()=>{observer.disconnect();for(const animation of running)animation.cancel();motion.removeEventListener('change',sync)};
  },[]);
  return <div ref={home} className="delhi-home">{children}</div>;
}
