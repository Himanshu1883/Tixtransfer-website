"use client";
import { useEffect, useRef, useState } from "react";
import { CalendarDays, MapPin, ChevronDown, ChevronLeft, ChevronRight, Check } from "lucide-react";
import { date } from "./data";

function iso(d: Date) {
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
}

export function EventFilters({ cities, city, from, choose, start }: {
  cities: string[]; city: string; from: string; choose: (value: string) => void; start: (value: string) => void;
}) {
  const [open, setOpen] = useState<"city" | "date" | null>(null);
  const [month, setMonth] = useState(new Date());
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  function close() { setOpen(null); trigger.current?.focus(); }
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(null); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const year = month.getFullYear(), m = month.getMonth();
  return <div className="eventPickers" ref={root} onBlur={e => { if (e.relatedTarget && !root.current?.contains(e.relatedTarget)) setOpen(null); }}
    onKeyDown={e => { if (e.key === "Escape") close(); }}>
    {(["city","date"] as const).map(kind => <div className="eventPicker" key={kind}>
      <button className="pickerToggle" aria-expanded={open === kind} onClick={e => {
        trigger.current = e.currentTarget;
        if (kind === "date") setMonth(from ? new Date(from+"T12:00:00") : new Date());
        setOpen(open === kind ? null : kind);
      }}>{kind === "city" ? <MapPin size={16}/> : <CalendarDays size={16}/>}
        {kind === "city" ? city || "All cities" : from ? "From "+date(from) : "Any date"} <ChevronDown size={14}/></button>
      {open === kind && <div className="pickerPanel">
        {kind === "city" ? ["",...cities.filter(Boolean)].map(value => <button key={value} aria-pressed={city===value}
          onClick={() => {choose(value); close();}}>{value || "All cities"}{city===value && <Check size={15}/>}</button>) : <>
          <div className="monthNav"><button aria-label="Previous month" onClick={() => setMonth(new Date(year,m-1,1))}><ChevronLeft size={16}/></button>
            <strong>{month.toLocaleString("en-GB",{month:"long",year:"numeric"})}</strong>
            <button aria-label="Next month" onClick={() => setMonth(new Date(year,m+1,1))}><ChevronRight size={16}/></button></div>
          <small>Show events starting from</small>
          <div className="calendarDays">{["Mo","Tu","We","Th","Fr","Sa","Su"].map(d=><small key={d}>{d}</small>)}
          {Array.from({length:new Date(year,m+1,0).getDate()},(_,i)=>{
            const day=new Date(year,m,i+1), value=iso(day);
            return <button key={value} style={i===0 ? {gridColumnStart:(day.getDay()+6)%7+1} : undefined}
              aria-label={date(value)} aria-pressed={from===value} onClick={()=>{start(value);close();}}>{i+1}</button>;
          })}</div><button onClick={()=>{start("");close();}}>Any date</button>
        </>}
      </div>}
    </div>)}
  </div>;
}
