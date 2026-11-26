import Link from 'next/link';
import { ArrowDown, ArrowUpRight } from 'lucide-react';
import { WaterMark } from '../water-mark';
import { HeroRim } from '../delhi/hero-rim';
import { DelhiConditions } from '../delhi/delhi-conditions';
import { HomeScroll } from '../delhi/home-scroll';
import { HomeGuide } from '../delhi/home-guide';
import './home.css';

export default function Home() {
  return <HomeScroll>
    <section className="home-intro" aria-labelledby="project-name">
      <div className="water-pocket">
        <HeroRim/>
        <div className="home-copy">
          <p className="home-location">Delhi · Transit intelligence</p>
          <h1 id="project-name">MOSAIC</h1>
          <p className="home-description">Explore Delhi’s bus and metro network, compare journey reliability, and study how a change in service could affect the city.</p>
          <div className="home-actions">
            <Link className="v3-primary" href="/map">Explore the map <ArrowUpRight size={17}/></Link>
            <Link className="home-plan" href="/plan">Plan a journey <span aria-hidden="true">→</span></Link>
          </div>
        </div>
        <div className="drop-well" aria-hidden="true">
          <div className="hero-drop"><WaterMark size={160}/></div>
        </div>
      </div>
      <a className="conditions-jump" href="#delhi-conditions"><ArrowDown size={16}/> Delhi conditions</a>
    </section>
    <DelhiConditions/>
    <HomeGuide/>
  </HomeScroll>;
}
