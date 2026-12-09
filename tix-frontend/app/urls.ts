import type { Entry } from './data';
export const directoryPaths: Record<string,string> = {events:'advance-search',competitions:'tournament-tickets',clubs:'teams',artists:'concerts-tickets',sports:'sports-tickets',cities:'city',venues:'stadiums'};
export function publicHref(href:string) {
  if(!href.startsWith('/en/'))return href;
  const [path,query]=href.slice(4).split('?');
  const mapped=directoryPaths[path] || (path==='sports/football' ? 'football-tickets' : undefined);
  return mapped ? '/en/'+mapped+(query?'?'+query:'') : href;
}
export function guideHref(entry: Pick<Entry,'path'|'href'>) {return entry.href || publicHref('/en/'+entry.path);}
export function directoryKey(href:string) {const path=href.replace(/^\/en\//,'');return Object.entries(directoryPaths).find(([,value])=>value===path)?.[0] || path;}
