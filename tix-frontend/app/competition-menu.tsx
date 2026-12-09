"use client";
import { guideHref, publicHref, directoryKey } from "./urls";
import Link from 'next/link';
import {useEffect,useState} from 'react';
import {ChevronRight} from 'lucide-react';
import {booking,date,type Catalog,type Entry} from './data';

const pending = new Map<string,Promise<Catalog>>();
function useBranch(path:string) {
  const [state,setState]=useState<{path:string;data?:Catalog;error?:boolean}>({path:''});
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    if(!path)return;
    let active=true;
    const key=path;
    if(!pending.has(key))pending.set(key,fetch('/api/discovery?'+new URLSearchParams({path,mode:'navigation'})).then(async response=>{if(!response.ok)throw new Error('Unavailable');return response.json();}));
    pending.get(key)!.then(data=>{if(active)setState({path,data});setTimeout(()=>pending.delete(key),30000);}).catch(()=>{pending.delete(key);if(active)setState({path,error:true});});
    return()=>{active=false;};
  },[path,retry]);
  return {data:state.path===path?state.data:undefined,error:state.path===path&&state.error,retry:()=>{setState({path:''});setRetry(n=>n+1);}};
}
export function CompetitionMenu({entries,close,id}:{entries:Entry[];close:()=>void;id:string}) {
  const [competition,setCompetition]=useState<Entry>();
  const [club,setClub]=useState<Entry>();
  const clubs=useBranch(competition?.path||'');
  const events=useBranch(club?.path||'');
  const choose=(entry:Entry)=>{if(entry.path!==competition?.path){setCompetition(entry);setClub(undefined);}};
  const status=(branch:ReturnType<typeof useBranch>,empty:string)=>branch.error?<p role="status">Unable to load. <button onClick={branch.retry}>Try again</button></p>:!branch.data?<p role="status">Loading…</p>:<p>{empty}</p>;
  return <div id={id} className="mega navMega cascadeMenu">
    <section><h3>Competitions</h3><div className="cascadeList">{entries.map(entry=><div className="cascadeChoice" key={entry.path} onMouseEnter={()=>choose(entry)} onFocus={()=>choose(entry)} data-selected={competition?.path===entry.path}><Link href={guideHref(entry)} onClick={close}>{entry.name}</Link><button aria-label={'Show '+entry.name+' clubs'} aria-expanded={competition?.path===entry.path} onClick={()=>choose(entry)}><ChevronRight size={14} aria-hidden="true"/></button></div>)}</div><Link href="/en/tournament-tickets" onClick={close}>View all competitions →</Link></section>
    <section><h3>{competition?.name||'Football clubs'}</h3>{!competition?<p>Choose a competition to explore its clubs.</p>:<><Link href={guideHref(competition)} onClick={close}>All competition events →</Link><div className="cascadeList">{clubs.data?.entries.length?clubs.data.entries.map(entry=><div className="cascadeChoice" key={entry.path} onMouseEnter={()=>setClub(entry)} onFocus={()=>setClub(entry)} data-selected={club?.path===entry.path}><Link href={guideHref(entry)} onClick={close}>{entry.name}</Link><button aria-label={'Show '+entry.name+' events'} aria-expanded={club?.path===entry.path} onClick={()=>setClub(entry)}><ChevronRight size={14} aria-hidden="true"/></button></div>):status(clubs,'No clubs with upcoming events in this competition.')}</div></>}</section>
    <section><h3>{club?.name||'Upcoming events'}</h3>{!club?<p>Choose a club to see its upcoming events.</p>:<><Link href={guideHref(club)} onClick={close}>All club events →</Link><div className="cascadeList">{events.data?.events.length?events.data.events.map(event=><Link key={event.id} href={booking(event)} onClick={close}><strong>{event.title}</strong><small>{date(event.date)} · {event.venue || event.city}</small></Link>):status(events,'No upcoming events for this club.')}</div></>}</section>
  </div>;
}
