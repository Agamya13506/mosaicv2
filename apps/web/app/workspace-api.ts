export type Provenance={source_type:string;source_id?:string};
export type Stop={id:string;name:string;lat:number;lon:number};
export type Route={id:string;name:string;stops:Stop[];buses:number};
export type Network={id:string;name:string;source_type:string;source_id:string;routes:Route[];stops:Stop[];vehicles:number};
export type Provider={name:string;configured:boolean;model:string};
export type Scenario={id:string;name:string;template:string;duration:number;multiplier:number;status?:string};
export type Forecast={route_id:string;route_name:string;value:number;lower:number;upper:number;label:string;provenance:Provenance};
export type Result={warning?:string;review?:{status:string;note?:string};strategies:{strategy:string;mean_wait:number;p95_wait:number;cost:number;capacity_violations:number;lower:number;upper:number}[];recommendation:{strategy?:string;summary:string;assumptions:string[];tradeoffs:string[];equity:unknown;disclaimer:string};provenance:Provenance};
export type Source={name:string;source_type:string;source_id:string;count:number;freshness:string;license:string};
export type Dashboard = {network: Network | null; scenarios: Scenario[]; provider: Provider};
const API=process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000/api/v1';

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(API + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: path === '/dashboard' ? AbortSignal.timeout(12000) : undefined,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : data.error?.message || 'The request could not be completed.');
  }
  return data;
}
