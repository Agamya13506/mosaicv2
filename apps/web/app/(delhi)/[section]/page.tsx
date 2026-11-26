import { notFound } from 'next/navigation';
import { destinations } from '../../delhi/routes';
import { LiveMap, Planner, Itinerary, Alerts } from '../../delhi/travel';
import { Reliability, ScenarioLab, Advisory, Coverage, Models, Evaluation } from '../../delhi/analysis';
const screens = {map:LiveMap,plan:Planner,itinerary:Itinerary,alerts:Alerts,reliability:Reliability,scenarios:ScenarioLab,advisory:Advisory,coverage:Coverage,models:Models,evaluation:Evaluation};
export const dynamicParams = false;
export function generateStaticParams() {return Object.keys(destinations).filter(section=>section!=='home').map(section=>({section}));}
export default async function Page({params}:{params:Promise<{section:string}>}) {
  const {section} = await params;
  if (!Object.hasOwn(screens,section)) notFound();
  const Screen=screens[section as keyof typeof screens];
  return <Screen/>;
}
