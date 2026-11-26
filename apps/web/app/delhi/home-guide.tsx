'use client';

import Link from 'next/link';
import { useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { SourceTag, Tabs, type Source } from './parts';

const guides = {
  Traveller: {
    question:'Can I count on this connection?',
    text:'Compare the arrival window of your bus with the departure of your next leg. A tight transfer deserves a closer look, even when the timetable makes it seem easy.',
    links:[['Journey planner','/plan'],['Closure notices and alternatives','/alerts']]
  },
  Planner: {
    question:'Where does service become uneven?',
    text:'Start with spacing between buses. Compare headways and run times by route, then explore how a closure or service change could alter the journey.',
    links:[['Route reliability','/reliability'],['Scenario lab','/scenarios']]
  },
  Dispatcher: {
    question:'What should I check before a hold?',
    text:'Review the gap to the buses ahead and behind, then check the stop for active hazards. Holding guidance is advisory only. The driver or dispatcher decides.',
    links:[['Hold advisor','/advisory'],['Active alerts','/alerts']]
  },
  Evaluator: {
    question:'How much evidence is behind an estimate?',
    text:'Check which routes and hours have matched observations. Use held-out journeys to compare arrival estimates against the timetable and historical median.',
    links:[['Data and coverage','/coverage'],['Replay evaluation','/evaluation']]
  }
};

const labels:[Source,string][]=[
  ['Scheduled','A published timetable or static map. Delhi bus stop times are approximate.'],
  ['Observed','A measurement from a real feed or a verified official notice.'],
  ['Predicted','A model output, such as a bus arrival window. Its accuracy depends on coverage and evaluation.'],
  ['Estimated','A quantity calculated from real inputs, such as expected waiting time from observed headways.'],
  ['Simulated','A what-if result from replaying or resampling recorded travel times.']
];

export function HomeGuide(){
  const [role,setRole]=useState<keyof typeof guides>('Traveller');
  const guide=guides[role];
  return <>
    <section className="home-guide" data-home-reveal aria-labelledby="guide-title">
      <div><h2 id="guide-title">Find your starting point</h2>
        <Tabs label="Explore by role" options={Object.keys(guides)} value={role}
          change={next=>setRole(next as keyof typeof guides)}/></div>
      <div className="guide-story" key={role}><h3>{guide.question}</h3><p>{guide.text}</p>
        <div className="guide-links">{guide.links.map(([name,href])=><Link href={href} key={href}>{name}<ArrowUpRight size={16}/></Link>)}</div>
      </div>
    </section>
    <section className="source-guide" data-home-reveal aria-labelledby="source-title">
      <div><h2 id="source-title">Read the evidence</h2><p>Look for these labels beside times, comparisons and route metrics.</p>
        <Link className="text-link" href="/coverage">Inspect data coverage <ArrowUpRight size={15}/></Link></div>
      <div>{labels.map(([source,description])=><details key={source}><summary><SourceTag source={source}/></summary><p>{description}</p></details>)}</div>
    </section>
  </>;
}
