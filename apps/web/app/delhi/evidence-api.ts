'use client';

import { useEffect, useState } from 'react';
import { z } from 'zod';

const count = z.number().int().nonnegative().nullish();
const metric = z.number().nullish();
export const statusSchema = z.object({
  provenance: z.object({source_type: z.literal('observed')}),
  collector: z.object({
    status: z.string(), last_successful_poll_utc: z.iso.datetime({offset:true}).nullish(),
    rows_last_poll: count, unique_vehicles_last_poll: count, unique_routes_last_poll: count
  }).nullable(),
  days_archived: z.array(z.string()),
  matching: z.object({
    matched_trips: count, low_confidence_trips: count, discarded_trips: count,
    discard_reasons: z.record(z.string(), z.number().int().nonnegative()).nullish()
  }).nullable()
});

const errors = z.object({mae_s: metric, rmse_s: metric}).nullish();
export const registrySchema = z.object({
  items: z.array(z.object({name:z.string()})),
  summary: z.object({
    version:z.string(), preliminary:z.boolean(), service_days: count,
    models:z.object({
      model_a_arrival:z.object({timetable:errors,historical_median:errors,xgboost:errors,
        interval_coverage_80pct:metric}).optional(),
      model_b_segment_stats:z.object({segments:count,routes_covered:count}).optional(),
      model_c_anomaly:z.object({flagged_rows:count,total_rows:count}).optional()
    })
  }).optional()
});

const base = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');

export function useEvidence<T>(path:string, schema:z.ZodType<T>) {
  const [data,setData] = useState<T>();
  const [failed,setFailed] = useState(false);
  const [attempt,setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const response = await fetch(base + path, {
          cache:'no-store', signal:AbortSignal.any([controller.signal, AbortSignal.timeout(12000)])
        });
        if (!response.ok) throw new Error('Request failed');
        const snapshot = schema.parse(await response.json());
        if (!controller.signal.aborted) { setData(snapshot); setFailed(false); }
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 30000);
      }
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path,schema,attempt]);
  return {data,failed,retry:()=>setAttempt(value=>value+1)};
}

export const reliabilitySchema = z.object({
  matched_stop_events:count,headway_observations:count,headway_cv:metric,expected_random_wait_s:metric,
  scheduled_headway_s:metric, scheduled_headway_source:z.string().nullish(), bunching_rate:metric,
  run_time_spread:z.object({p10_s:metric,p50_s:metric,p90_s:metric}).nullable(),
  provenance:z.object({counts:z.literal('observed'),metrics:z.literal('estimated')})
});

export const anomalySchema = z.object({
  items:z.array(z.object({entity_id:z.string(), observed_at:z.string(), triggered_rules:z.array(z.string())})),
  source_type:z.literal('predicted'), preliminary:z.boolean()
});

export const modelHistorySchema = z.object({
  active: z.object({ version: z.string(), previous_version: z.string().nullish(), service_days: count }).nullish(),
  postgis_configured: z.boolean().optional(),
  auto_retrain: z.object({
    enabled: z.boolean(),
    schedule_ist: z.string().optional(),
    last_auto_run_date: z.string().nullish(),
  }).optional(),
  items: z.array(z.object({
    timestamp_utc: z.string(),
    action: z.string().optional(),
    challenger_version: z.string().optional(),
    restored_version: z.string().optional(),
    challenger_mae_s: metric,
    champion_mae_s: metric,
    promoted: z.boolean().optional(),
    reason: z.string(),
    drift: z.object({ drift_detected: z.boolean().optional(), delta_mae_s: metric }).optional(),
  })),
});
