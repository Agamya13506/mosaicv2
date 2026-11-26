'use client';
import { useId } from 'react';
import type { ReactNode } from 'react';

export type Source = 'Scheduled'|'Observed'|'Predicted'|'Estimated'|'Simulated';
export function SourceTag({source}:{source:Source}) {
  return <span className={'source-tag '+source.toLowerCase()}>{source}</span>;
}
export function Panel({title,children}:{title:string;children:ReactNode}) {
  return <section className="v3-panel"><h2>{title}</h2>{children}</section>;
}
export function Metric({title,source,value}:{title:string;source:Source;value?:string|number|null}) {
  return <div className="metric-line"><span>{title}</span><SourceTag source={source}/><strong>{value ?? 'Unknown'}</strong></div>;
}
export function Tabs({label,options,value,change}:{label:string;options:readonly string[];value:string;change:(s:string)=>void}) {
  return <div role="group" aria-label={label} className="v3-tabs">{options.map(option=>
    <button key={option} aria-pressed={value===option} onClick={()=>change(option)}>{option}</button>)}</div>;
}
export function Unavailable({children}:{children:ReactNode}) {
  return <p className="offline-note">{children}</p>;
}
export function Select({label,options,value,change}:{label:string;options:string[];value:string;change:(v:string)=>void}) {
  const id=useId();
  return <div className="v3-field"><label htmlFor={id}>{label}</label><select id={id} value={value} onChange={e=>change(e.target.value)}>{options.map(v=><option key={v}>{v}</option>)}</select></div>;
}
