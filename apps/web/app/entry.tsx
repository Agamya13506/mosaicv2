'use client';
import { useState } from 'react';
import { WaterMark } from './water-mark';

export function Entry({askName,onEnter,diving,onSkip}:{onSkip?:()=>void;diving:boolean;askName:boolean;onEnter:(name:string)=>void}) {
  const [name,setName]=useState('');
  return <main className="entry-scene" data-diving={diving || undefined}>
    <div className="entry-card">
      <WaterMark size={60} flowing/><strong className="wordmark">MOSAIC</strong>
      {askName ? <form onSubmit={e=>{e.preventDefault();if(name.trim())onEnter(name.trim())}}>
        <h1>Your workspace</h1><label htmlFor="planner">What should we call you?</label>
        <input id="planner" autoComplete="given-name" maxLength={50} required value={name} onChange={e=>setName(e.target.value)}/>
        <button className="button primary" disabled={!name.trim()}>Open workspace</button>
        {onSkip&&<button type="button" className="entry-skip" onClick={onSkip}>Continue without a name</button>}
      </form> : <p role="status">Opening workspace…</p>}
    </div></main>;
}
