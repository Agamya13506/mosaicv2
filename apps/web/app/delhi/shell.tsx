'use client';
import { createContext,useContext,useEffect,useState } from 'react';
import { usePathname,useRouter } from 'next/navigation';
import Link from 'next/link';
import { House,Map,Route,Bell,SlidersHorizontal,Database } from 'lucide-react';
import { WaterMark } from '../water-mark';
import { Entry } from '../entry';
import { WaterSurface } from '../water-surface';
import { entryRevealMs,waterEntryEvent } from '../water-entry-motion';
import { LiquidNavigation,ViewTransition } from '../liquid-motion';
import { destinations,pathFor,type Destination } from './routes';

const navigation = [{id:'home',name:'Home',icon:House},{id:'map',name:'Map',icon:Map},{id:'plan',name:'Plan',icon:Route},{id:'alerts',name:'Alerts',icon:Bell},{id:'reliability',name:'Operations',icon:SlidersHorizontal},{id:'coverage',name:'Evidence',icon:Database}] as const;
const operations:Destination[]=['reliability','scenarios','advisory'];
const evidence:Destination[]=['coverage','models','evaluation'];
const initialJourney={
  from:'',to:'',fromId:'',toId:'',
  fromLatLon:null as [number,number]|null,
  toLatLon:null as [number,number]|null,
  departure:'',preset:'Most reliable',selectedPlan:null as unknown
};
const JourneyContext=createContext({draft:initialJourney,update:(_values:Partial<typeof initialJourney>)=>{}});
export const useJourney=()=>useContext(JourneyContext);

export function DelhiShell({children}:{children:React.ReactNode}) {
  const router=useRouter(),pathname=usePathname();
  const page=(pathname.split('/')[1]||'home') as Destination;
  const group=operations.includes(page)?operations:evidence.includes(page)?evidence:[];
  const active=group[0]??(page==='itinerary'?'plan':page);
  const [draft,setDraft]=useState(initialJourney);
  const [phase,setPhase]=useState<'opening'|'welcome'|'diving'|'ready'>('opening');
  useEffect(()=>{
    let returning=false;
    try { returning=Boolean(localStorage.getItem('mosaic-planner')?.trim() || sessionStorage.getItem('delhi-guest')); } catch {}
    setPhase(returning?'diving':'welcome');
  },[]);
  function enter(name?:string) {
    try {
      if(name) localStorage.setItem('mosaic-planner',name);
      else sessionStorage.setItem('delhi-guest','1');
    } catch {}
    setPhase('diving');
  }
  useEffect(()=>{
    if(phase!=='diving') return;
    const motion=matchMedia('(prefers-reduced-motion: reduce)');
    const finish=()=>setPhase('ready');
    if(motion.matches){finish();return;}
    window.dispatchEvent(new Event(waterEntryEvent));
    const timer=window.setTimeout(finish,entryRevealMs);
    const settle=()=>{if(motion.matches)finish()};
    motion.addEventListener('change',settle);
    return ()=>{clearTimeout(timer);motion.removeEventListener('change',settle)};
  },[phase]);
  return <JourneyContext.Provider value={{draft,update:values=>setDraft(old=>({...old,...values}))}}>
    <div className="delhi">
      <WaterSurface/>
      {phase!=='ready'&&<Entry askName={phase==='welcome'} diving={phase==='diving'} onEnter={enter} onSkip={()=>enter()}/>}
      <div className="delhi-workspace" hidden={phase!=='ready'}>
      <header className="v3-header"><Link href="/" className="v3-brand"><WaterMark size={35}/><strong>MOSAIC</strong></Link>
      <span className="brand-city">Delhi transit intelligence</span><Link className="connection" href="/coverage"><i/>Feed status</Link></header>
      <div className="v3-frame"><aside className="v3-rail"><LiquidNavigation active={active}>{navigation.map(({id,name,icon:Icon})=>
        <button key={id} className="nav-item" aria-label={name} aria-current={active===id?'page':undefined} onClick={()=>router.push(pathFor(id))}><Icon size={21}/><span>{name}</span></button>)}</LiquidNavigation></aside>
      <main className="v3-main"><ViewTransition view={page}>{page!=='home'&&<header className="v3-title"><p>{evidence.includes(page)?'Evidence':operations.includes(page)?'Operations':'Delhi network'}</p><h1>{destinations[page]}</h1></header>}
      {group.length>0&&<nav className="subnav" aria-label="Section">{group.map(id=><Link key={id} href={pathFor(id)} aria-current={id===page?'page':undefined}>{destinations[id]}</Link>)}</nav>}
      {children}</ViewTransition></main></div>
      </div>
    </div>
  </JourneyContext.Provider>;
}
