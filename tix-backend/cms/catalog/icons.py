def catalog_icon(kind, label=''):
    value = str(label).lower()
    if any(word in value for word in ('formula', 'grand prix', 'f1')):
        return 'car'
    if kind in ('performer', 'artist'):
        return 'mic'
    if kind == 'tournament':
        return 'trophy'
    if any(word in value for word in ('concert', 'music', 'pop', 'comedy', 'show')):
        return 'mic'
    if 'football' in value or kind == 'team':
        return 'football'
    if 'tennis' in value:
        return 'tennis'
    return 'ticket'
