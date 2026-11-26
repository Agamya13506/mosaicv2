'use client';
import { useEffect,useState } from 'react';

const clock=new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',hour:'numeric',minute:'2-digit'});

export function DelhiClock() {
  const [label,setLabel]=useState('');
  useEffect(()=>{
    const update=()=>setLabel(clock.format(Date.now()));
    update();
    const timer=window.setInterval(update,15000);
    return ()=>window.clearInterval(timer);
  },[]);
  return <span>Local time · {label ? label+' IST' : 'Asia/Kolkata'}</span>;
}
