'use client';

import { useEffect, useState } from 'react';
import { Droplets, Thermometer, Wind } from 'lucide-react';
import { z } from 'zod';
import { DelhiClock } from './delhi-clock';
import { SourceTag, type Source } from './parts';

const location = 'latitude=28.6139&longitude=77.209&timeformat=unixtime';
const weatherUrl = `https://api.open-meteo.com/v1/forecast?${location}&current=temperature_2m,relative_humidity_2m`;
const airQualityUrl = `https://air-quality-api.open-meteo.com/v1/air-quality?${location}&current=us_aqi`;
const refreshMs = 15 * 60 * 1000;
const readingTime = z.number().int().positive().max(8.64e12);
const weatherSchema = z.object({ current: z.object({
  time: readingTime,
  temperature_2m: z.number().nullish(),
  relative_humidity_2m: z.number().min(0).max(100).nullish()
}) });
const airQualitySchema = z.object({ current: z.object({
  time: readingTime,
  us_aqi: z.number().nonnegative().nullish()
}) });

function useConditionsFeed<T>(url: string, schema: z.ZodType<T>, attempt: number) {
  const [state, setState] = useState<{data?: T; failed: boolean; completedAttempt: number}>({
    failed: false, completedAttempt: 0,
  });
  useEffect(() => {
    const connection = new AbortController();
    let nextRefresh: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const response = await fetch(url, {
          signal: AbortSignal.any([connection.signal, AbortSignal.timeout(8000)]),
          credentials: 'omit',
        });
        if (!response.ok) throw new Error('Conditions request failed');
        const data = schema.parse(await response.json());
        if (!connection.signal.aborted) setState({ data, failed: false, completedAttempt: attempt });
      } catch {
        if (!connection.signal.aborted) {
          setState(previous => ({ ...previous, failed: true, completedAttempt: attempt }));
        }
      } finally {
        if (!connection.signal.aborted) nextRefresh = setTimeout(refresh, refreshMs);
      }
    }
    void refresh();
    return () => {
      connection.abort();
      clearTimeout(nextRefresh);
    };
  }, [url, schema, attempt]);
  return state;
}

const delhiTime = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});
const number = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 });

function Reading({ label, unit, value, time, failed, source, icon: Icon }: {
  label: string;
  unit: string;
  value?: number | null;
  time?: number;
  failed: boolean;
  source: Source;
  icon: typeof Thermometer;
}) {
  const date = time === undefined ? undefined : new Date(time * 1000);
  const available = value != null && date !== undefined;
  const stale = date !== undefined && Date.now() - date.getTime() > 60 * 60 * 1000;
  return <div className="conditions-reading">
    <Icon aria-hidden="true" size={23}/>
    <h3>{label}</h3>
    <p className="conditions-value">{available
      ? <>{number.format(value)} <small>{unit}</small></>
      : <span>{failed || date ? 'Unavailable' : 'Loading…'}</span>}</p>
    {available && <div className="conditions-provenance">
      <SourceTag source={source}/>
      <time dateTime={date.toISOString()}>{stale ? 'Stale · ' : failed ? 'Last available · ' : ''}{delhiTime.format(date)} IST</time>
    </div>}
  </div>;
}

export function DelhiConditions() {
  const [attempt, setAttempt] = useState(0);
  const weatherFeed = useConditionsFeed(weatherUrl, weatherSchema, attempt);
  const airQualityFeed = useConditionsFeed(airQualityUrl, airQualitySchema, attempt);
  const weather = weatherFeed.data?.current;
  const airQuality = airQualityFeed.data?.current;
  const incomplete = weatherFeed.failed || airQualityFeed.failed
    || (weather !== undefined && (weather.temperature_2m == null || weather.relative_humidity_2m == null))
    || (airQuality !== undefined && airQuality.us_aqi == null);
  const pendingRetry = weatherFeed.completedAttempt < attempt || airQualityFeed.completedAttempt < attempt;

  return <section id="delhi-conditions" className="city-conditions" data-home-reveal aria-labelledby="conditions-heading">
    <header><h2 id="conditions-heading">Outside in Delhi</h2><DelhiClock/></header>
    <div className="conditions-readings">
      <Reading label="Air temperature" unit="°C" value={weather?.temperature_2m} time={weather?.time}
        failed={weatherFeed.failed} source="Predicted" icon={Thermometer}/>
      <Reading label="Air quality" unit="US AQI" value={airQuality?.us_aqi} time={airQuality?.time}
        failed={airQualityFeed.failed} source="Estimated" icon={Wind}/>
      <Reading label="Relative humidity" unit="%" value={weather?.relative_humidity_2m} time={weather?.time}
        failed={weatherFeed.failed} source="Predicted" icon={Droplets}/>
    </div>
    {(incomplete || pendingRetry) && <div className="conditions-recovery">
      <span role="status">{pendingRetry ? 'Refreshing conditions…' : 'Some current values could not be loaded.'}</span>
      <button type="button" className="v3-secondary" disabled={pendingRetry}
        onClick={() => setAttempt(previous => previous + 1)}>Retry</button>
    </div>}
    <p className="conditions-note">
      Central Delhi model data from <a href="https://open-meteo.com/">Open-Meteo</a> and <a href="https://ads.atmosphere.copernicus.eu/datasets/cams-global-atmospheric-composition-forecasts">Copernicus CAMS</a>.
      {' '}For station readings, see <a href="https://mausam.imd.gov.in/Delhi/">IMD Delhi</a> and the <a href="https://www.airquality.cpcb.gov.in/AQI_NCR/">CPCB dashboard</a>.
    </p>
  </section>;
}
