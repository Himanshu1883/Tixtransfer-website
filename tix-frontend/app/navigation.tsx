"use client";
import { guideHref, publicHref, directoryKey } from "./urls";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, useEffect, useRef } from "react";
import { ChevronDown, Menu, X, ArrowUpRight, ArrowRight } from "lucide-react";
import { sections, live } from "./data";
import type { Catalog, StorefrontSite } from "./data";
import { CompetitionMenu } from "./competition-menu";
import { GuideImage } from "./catalog-image";
const copy = (site: StorefrontSite | undefined, key: string, fallback: string) => typeof site?.[key] === 'string' ? site[key] as string : fallback;

export function Header({groups, site}: {groups: Catalog['groups']; site?: StorefrontSite}) {
  const [open,setOpen] = useState('');
  const [mobile,setMobile] = useState(false);
  const root = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const triggers = useRef<Record<string,HTMLButtonElement|null>>({});
  const path = usePathname();
  const [scrolled,setScrolled] = useState(false);
  useEffect(()=>{const update=()=>setScrolled(window.scrollY>24);update();window.addEventListener('scroll',update,{passive:true});return()=>window.removeEventListener('scroll',update);},[]);
  useEffect(() => {setOpen('');setMobile(false);},[path]);
  useEffect(() => {
    const close = (event: PointerEvent) => {if (!root.current?.contains(event.target as Node)) {setOpen('');setMobile(false);}};
    document.addEventListener('pointerdown',close);
    return () => document.removeEventListener('pointerdown',close);
  },[]);
  const menu = site?.menus?.header;
  const links = menu ? (menu.visible ? menu.items : []) : [
    ...Object.entries(sections).map(([key,title])=>({title,href:'/en/'+key})),
  ];
  const brand = copy(site,'brand_name','TixTransfer');
  const logo = copy(site,'logo','/tixtransfer.png');
  const entries = Object.values(groups).flat();
  const columnsFor = (href: string) => {
    if (href === '/en/sports/football' || directoryKey(href) === 'competitions') return ['competitions','clubs'];
    if (directoryKey(href) === 'sports') return ['sports','competitions'];
    const key = directoryKey(href);
    return key in groups ? [key] : [];
  };
  const closeMenus = () => {setOpen('');setMobile(false);};
  return <header className={"mast polishedNav overlayNav"+(scrolled || mobile || path!=="/en" ? " solidNav" : "")} ref={root}
    onBlur={event => {if(!event.currentTarget.contains(event.relatedTarget)) setOpen('');}}
    onKeyDown={event => {if(event.key === 'Escape'){event.preventDefault();if(open){triggers.current[open]?.focus();setOpen('');}else{setMobile(false);toggle.current?.focus();}}}}>
    <div className="wrap navTop">
      <Link href="/en" aria-label={brand+' home'} className="brandLink">{logo ? <img className="brand" src={logo} alt={brand} /> : <span>{brand}</span>}</Link>
    <nav id="storefront-navigation" className={'navCategories'+(mobile ? ' opened' : '')} aria-label="Main navigation" onMouseLeave={()=>{if(!mobile)setOpen('');}}>
      <div className="wrap navItems">{links.map(({href,title},index) => {
        const id='nav-'+index;
        const columns=columnsFor(href);
        const cascade=directoryKey(href)==='competitions' || href==='/en/sports/football';
        if(!columns.length) return <Link key={id} href={publicHref(href)} onClick={closeMenus} aria-current={path===href ? 'page' : undefined}>{title}</Link>;
        return <div className="navGroup" key={id} onMouseEnter={()=>{if(matchMedia('(hover: hover)').matches && !mobile)setOpen(id);}}>
          <button ref={element=>{triggers.current[id]=element;}} aria-expanded={open===id} aria-controls={id+'-panel'} aria-current={path===href ? 'page' : undefined} onClick={()=>setOpen(open===id ? '' : id)}>{title}<ChevronDown size={14} aria-hidden="true"/></button>
          {open===id && cascade ? <CompetitionMenu entries={groups.competitions} close={closeMenus} id={id+'-panel'} /> : open===id && <div id={id+'-panel'} className={'mega navMega'+(columns.length===1?' singleColumn':'')}>
            <div className="megaIntro"><div><small>Explore</small><h2>{title}</h2></div><Link href={publicHref(href)} onClick={closeMenus}>View all <ArrowRight size={15} aria-hidden="true"/></Link></div>
            <div className="megaColumns">{columns.map(key=><section key={key}><h3>{sections[key] || title}</h3><div className="megaLinks">{groups[key].slice(0,8).map(entry=><Link href={guideHref(entry)} key={entry.path} onClick={closeMenus}><GuideImage src={entry.image} path={entry.path}/><span>{entry.name}</span><ArrowUpRight size={13} aria-hidden="true"/></Link>)}</div><Link className="megaBrowse" href={publicHref('/en/'+key)} onClick={closeMenus}>Browse all {(sections[key]||title).toLowerCase()} <ArrowRight size={14} aria-hidden="true"/></Link></section>)}</div>
          </div>}
        </div>;
      })}</div>
    </nav>
      {copy(site,'help_label','Help') && <a className="utility" href={copy(site,'help_url',live+'/faq')}>{copy(site,'help_label','Help')}</a>}
      {copy(site,'cta_label','Find tickets') && <Link className="navcta" href={publicHref(copy(site,'cta_url','/en/events'))}>{copy(site,'cta_label','Find tickets')} <ArrowUpRight size={15} aria-hidden="true" /></Link>}
      <button ref={toggle} className="hamb" aria-label={mobile ? 'Close navigation' : 'Open navigation'} aria-expanded={mobile} aria-controls="storefront-navigation" onClick={()=>{setMobile(!mobile);setOpen('');}}>{mobile ? <X size={22}/> : <Menu size={22}/>}</button>
    </div>
  </header>;
}
export function Footer({site}: {site?: StorefrontSite}) {
  const defaults = {
    footer_explore: {heading:'Explore',visible:true,items:Object.entries(sections).map(([key,title]) => ({title,href:'/en/'+key}))},
    footer_support: {heading:'Support',visible:true,items:[{title:'Help centre',href:live+'/faq'},{title:'Contact us',href:live+'/contact-us'},{title:'About TixTransfer',href:live+'/about-us'}]},
    footer_legal: {heading:'Legal',visible:true,items:[{title:'Terms and conditions',href:live+'/terms-and-conditions'},{title:'Privacy policy',href:live+'/legal-privacy-policy'}]},
  };
  const logo = copy(site,'logo','/tixtransfer.png');
  const brand = copy(site,'brand_name','TixTransfer');
  return <footer><div className="foot wrap"><div><Link href="/en">{logo ? <img className="brand" alt={brand} src={logo} /> : <span>{brand}</span>}</Link><p>{copy(site,'tagline','Football, concerts and live events.')}</p></div>
    {Object.entries(defaults).map(([key,fallback]) => {
      const menu = site?.menus?.[key] || fallback;
      return menu.visible ? <div key={key}><h3>{menu.heading}</h3>{menu.items.map((item,index) => <Link key={index} href={publicHref(item.href)}>{item.title}</Link>)}</div> : null;
    })}
  </div></footer>;
}
