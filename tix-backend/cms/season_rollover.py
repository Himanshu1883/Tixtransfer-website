"""Prepare reviewed copy changes; never rename routes or publish automatically."""
import re
from cms.editorial import authorise, EditorialError, page_rows, fingerprint, create_revision
from cms.models import SitePage


def prepare_season_draft(page_id, actor, previous, upcoming):
    authorise(actor)
    pattern=r'20\d{2}(?:[/–-](?:\d{2}|20\d{2}))?'
    if not re.fullmatch(pattern,previous) or not re.fullmatch(pattern,upcoming) or previous==upcoming:
        raise EditorialError('Enter different season labels, for example 2025/26 and 2026/27.')
    page=SitePage.objects.get(pk=page_id)
    rows=page_rows(page)
    token=re.compile(r'(?<!\d)'+re.escape(previous)+r'(?!\d)')
    changes=[]
    for (kind,pk),row in rows.items():
        for field in ('title','seo_title','heading','subheading'):
            original=getattr(row,field,None)
            if not isinstance(original,str):continue
            updated=token.sub(upcoming,original)
            if updated!=original:changes.append({'object_type':kind,'object_id':pk,'field':field,'value':updated})
    if not changes:raise EditorialError('No matching season labels in the page headings or SEO title. Review body copy separately.')
    return create_revision(page.pk,actor,fingerprint(rows),changes,
        f'Season review: {previous} → {upcoming}. Review dates and body copy before publishing.')
