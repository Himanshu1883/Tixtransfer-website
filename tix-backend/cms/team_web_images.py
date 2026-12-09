"""Team-specific photo discovery; uploads use the shared CMS media importer."""
import re
from cms.tournament_web_images import normalized

NATIONS = set('albania armenia austria belarus belgium bosnia-and-herzegovina bulgaria cyprus czech-republic denmark estonia faroe-islands finland france georgia germany greece hungary iceland ireland israel italy kazakhstan kosovo moldova montenegro netherlands north-macedonia northern-ireland norway poland portugal romania san-marino scotland serbia slovakia slovenia spain sweden switzerland turkey ukraine wales azerbaijan croatia england liechtenstein andorra lithuania latvia luxembourg'.split())
ALIASES = {
 'brighton-hove-albion':['Brighton Hove Albion'], 'bayern-munich':['Bayern Munich','Bayern Munchen'],
 'borussia-monchengladbach':['Borussia Monchengladbach'], 'rennais':['Stade Rennais','Rennes'],
 'rcd-espanyol':['Espanyol'], 'fc-koln':['FC Koln','FC Cologne'], 'como-fc':['Como 1907'],
 'elche-cf':['Elche CF','Elche'], 'villarreal-cf':['Villarreal CF','Villarreal'],
 'frosinone-calcio':['Frosinone'], 'es-troyes-ac':['Troyes','ESTAC'], 'paris-saint-germain':['Paris Saint Germain','PSG'],
 'inter-milan':['Inter Milan','Internazionale'], 'ac-milan':['AC Milan'], 'brest':['Stade Brestois','Brest'],
 'lille':['Lille OSC','LOSC'], 'nice':['OGC Nice'], 'lens':['RC Lens'], 'lyon':['Olympique Lyonnais'],
 'marseille':['Olympique Marseille'], 'monaco':['AS Monaco'], 'le-mans':['Le Mans FC'],
 'stuttgart':['VfB Stuttgart'], 'schalke':['Schalke 04'], 'bournemouth':['AFC Bournemouth'],
 'le-havre':['Le Havre AC'], 'strasbourg':['RC Strasbourg'], 'lorient':['FC Lorient'],
 'ireland':['Republic of Ireland'], 'turkey':['Turkey','Turkiye'], 'czech-republic':['Czech Republic','Czechia'],
}

def is_placeholder(page):
    return page.slug in ('tbc','test-event','the-thorns') or bool(re.fullmatch(r'(?:[a-f][1-4]|[1-3][a-f]|3-[a-f]+|w\d+)',page.slug))

def discovery(page):
    national = page.slug in NATIONS
    names = ALIASES.get(page.slug, [page.title.replace('&',' ').replace(' Tickets','')])
    stadium = str((page.extra or {}).get('stadium_name') or '').strip()
    from cms.content.team_pack_registry import get_team_storefront_pack
    pack = get_team_storefront_pack(page.slug, page.title) or {}
    for section in pack.get('source_sections', []):
        for block in section.get('blocks', []):
            for row in block.get('rows', []):
                if len(row) > 1 and normalized(str(row[0])) in ('stadium','home stadium','home ground','ground','home venue'):
                    stadium = re.split(r',|\(| – | — ',str(row[1]))[0].strip()
    if stadium.lower() in ('tba','tbc','wembley stadium') or national:
        stadium = ''
    names = [normalized(n) for n in names]
    queries = ([f'{names[0]} national football team', f'{names[0]} national football team match', f'{names[0]} UEFA Euro'] if national else [f'{names[0]}', f'{names[0]} stadium'])
    if stadium:
        queries.insert(0, stadium)
    aliases = names + ([normalized(stadium)] if stadium else [])
    def relevant(photo):
        title = normalized(photo['title'])
        context = normalized(photo['title']+' '+photo['description']+' '+photo.get('subjects',''))
        if any(word in title for word in ('bilet', 'ticket', 'billet', 'autograph', 'sticker', 'trading card', 'pennant', 'match programme', 'jersey', 'shirt', 'kit ')):
            return False
        if any(word in context for word in ('women','ladies','feminin','feminine','basketball','rugby','volleyball','ice hockey','american football')):
            return False
        if national and (not any(term in context for term in ('national', 'uefa euro', 'fifa world cup')) or any(word in title for word in ('federation','headquarters','museum','building','office','embassy','castle','school','conference'))):
            return False
        if page.slug == 'arsenal' and any(term in context for term in ('tula','sarandi','kyiv','kiev')):
            return False
        if not any(re.search(r'\b'+re.escape(n)+r'\b', context) for n in aliases):
            return False
        return any(word in context for word in ('football','soccer','stadium','stadion','stadio','stade','futbol','fussball','calcio','uefa euro','fifa world cup'))
    return queries, relevant
