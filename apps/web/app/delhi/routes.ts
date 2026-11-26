export const destinations = {
  home:'Home', map:'Live map', plan:'Plan a journey', itinerary:'Itinerary detail', alerts:'Alerts',
  reliability:'Reliability', scenarios:'Scenario lab', advisory:'Advisory',
  coverage:'Data & coverage', models:'Pipeline & models', evaluation:'Evaluation'
} as const;
export type Destination = keyof typeof destinations;
export const pathFor = (id:Destination) => id==='home' ? '/' : '/'+id;
