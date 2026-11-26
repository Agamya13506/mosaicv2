import { Sparkles } from 'lucide-react';
export function Tag({type='synthetic'}:{type?:string}){return <span className={'tag '+type}>{type}</span>}
export function Empty({title,children}:{title:string;children?:React.ReactNode}){return <div className="empty"><div className="empty-symbol"><Sparkles size={28}/></div><h3>{title}</h3><p>{children||'Generate a demo network to get started.'}</p></div>}
