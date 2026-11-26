import { useState } from 'react';
import type { Network, Stop } from './workspace-api';
import { Empty } from './workspace-parts';

type Props = { network: Network|null; selectedRoute:string; setSelectedRoute:(s:string)=>void; showStops:boolean; setShowStops:(s:boolean)=>void; generate:()=>Promise<void> };
export default function NetworkScreen({ network, selectedRoute, setSelectedRoute, showStops, setShowStops, generate }: Props) {
 if (!network) return <div className="glass"><Empty title="A network comes first."/><button className="button primary centered" onClick={()=>void generate()}>Generate demo network</button></div>;
 const selected = network.routes.find(route => route.id === selectedRoute);
 return <section className="network-layout" aria-label="Network explorer">
   <figure className="map-figure">
     <NetworkMap network={network} selected={selectedRoute} showStops={showStops} select={setSelectedRoute}/>
     <figcaption>Schematic network · Synthetic data</figcaption>
   </figure>
   <div className="network-tools">
     <section className="glass network-layers">
       <h3>Map layers</h3>
       <label><input type="checkbox" checked={showStops} onChange={e=>setShowStops(e.target.checked)}/> Show stops</label>
     </section>
     <section className="glass route-picker">
       <span className="eyebrow">NETWORK EXPLORER</span>
       <h2>{selected?.name || 'Explore routes'}</h2>
       <p>{selected ? selected.stops.length+' stops · '+selected.buses+' buses' : 'Select a route to see its service.'}</p>
       <div className="route-pills">{network.routes.map(route =>
         <button key={route.id} aria-pressed={selectedRoute===route.id}
           className={selectedRoute===route.id?'selected':''} onClick={()=>setSelectedRoute(route.id)}>
           {route.name}
         </button>)}</div>
     </section>
   </div>
 </section>;
}
function NetworkMap({network,selected,showStops,select}:{network:Network;selected:string;showStops:boolean;select:(s:string)=>void}){
 const [pulse, setPulse] = useState<{stop: Stop; route: string; tick: number} | null>(null);
 const stops=network.routes.flatMap(r=>r.stops);const lats=stops.map(s=>s.lat),lons=stops.map(s=>s.lon);const minLat=Math.min(...lats),maxLat=Math.max(...lats),minLon=Math.min(...lons),maxLon=Math.max(...lons);const xy=(s:Stop)=>[110+(s.lon-minLon)/(maxLon-minLon||1)*820,70+(maxLat-s.lat)/(maxLat-minLat||1)*460];return <svg className="network-svg" viewBox="0 0 1100 650" role="group" aria-label="Synthetic route network schematic"><defs><pattern id="roads" width="100" height="85" patternTransform="rotate(12)" patternUnits="userSpaceOnUse"><path d="M0 0H100V85" fill="none" stroke="white" strokeWidth="12"/></pattern></defs><rect width="1100" height="650" fill="#DCEEFF"/><rect width="1100" height="650" fill="url(#roads)"/><path d="M900 -50C650 190 1050 350 820 720" fill="none" stroke="#7DA7D9" strokeWidth="50" opacity=".3"/>{network.routes.map((r,i)=><g key={r.id} onClick={()=>select(r.id)} role="button" tabIndex={0} aria-label={r.name} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(r.id);if(r.stops[0])setPulse({stop:r.stops[0],route:r.id,tick:e.timeStamp})}}}><polyline points={r.stops.map(s=>xy(s).join(',')).join(' ')} fill="none" stroke="white" strokeWidth={selected===r.id?12:8}/><polyline points={r.stops.map(s=>xy(s).join(',')).join(' ')} fill="none" stroke={selected===r.id?'#2F4860':['#4A7BB8','#7DA7D9','#2F4860'][i%3]} strokeWidth={selected===r.id?7:4}/>{selected===r.id && <polyline className="route-crest" aria-hidden="true" points={r.stops.map(s=>xy(s).join(',')).join(' ')} pathLength={100} fill="none" stroke="#fff3b5" strokeWidth={4} strokeLinecap="round"/>}{showStops&&r.stops.map(s=><circle key={s.id} onClick={e=>setPulse({stop:s,route:r.id,tick:e.timeStamp})} cx={xy(s)[0]} cy={xy(s)[1]} r={selected===r.id?5:3} fill="white" stroke="#2F4860" strokeWidth="1.5"><title>{s.name}</title></circle>)}</g>)}{showStops && pulse && pulse.route===selected && <circle key={pulse.tick} className="stop-ring" cx={xy(pulse.stop)[0]} cy={xy(pulse.stop)[1]} r={6} fill="none" stroke="#4a7bb8" strokeWidth={1.5}/>}</svg>}
