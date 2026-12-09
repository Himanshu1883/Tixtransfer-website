"""Optimistic concurrency and a field-level journal for the existing SEO editor."""
import hashlib
import json

from cms.models import SEOChange
from cms.seo import PAGE_DEFAULTS, SECTION_DEFAULTS


def editor_revision(page, sections, items):
    # Hash all content dependencies, including unrelated edits, without retaining
    # their contents in the audit log. No inventory or customer data is read.
    records = [page, *sections, *items]
    state = [{field.attname: getattr(row, field.attname)
              for field in row._meta.concrete_fields} for row in records]
    return hashlib.sha256(json.dumps(state, sort_keys=True, default=str,
                                    ensure_ascii=False).encode()).hexdigest()


def seo_snapshot(page, sections, items):
    result = {}
    for field in ('title', 'slug', 'is_published', 'search_index_approved', 'seo_title', 'seo_description', 'seo_image_url'):
        result[f'page.{field}'] = getattr(page, field)
    for prefix, row, allowed in [('page', page, PAGE_DEFAULTS),
            *[(f'section.{r.pk}', r, SECTION_DEFAULTS) for r in sections],
            *[(f'item.{r.pk}', r, {'image_alt': '', 'image_decorative': False}) for r in items]]:
        extra = row.extra if isinstance(row.extra, dict) else {}
        seo = extra.get('seo') or {}
        for key in allowed:
            result[f'{prefix}.seo.{key}'] = seo.get(key)
        if prefix.startswith('section.'):
            for key in ('heading_tag', 'subheading_tag'):
                result[f'{prefix}.{key}'] = extra.get(key)
    return result


def record_change(page, actor, before, after, before_revision, after_revision, *, source="dashboard.seo"):
    changes = [{'field': key, 'before': before.get(key), 'after': after.get(key)}
               for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)]
    if changes:
        return SEOChange.objects.create(page_id=page.pk, actor_id=str(actor.pk),
            before_revision=before_revision, after_revision=after_revision, changes=changes, source=source)


def restore_change(page, actor, entry, sections, items):
    """Reverse only this change, refusing to overwrite any later SEO edit.

    Caller holds row locks and a transaction. Inventory, translations and order
    records are deliberately outside the restoration scope.
    """
    from copy import deepcopy
    current = seo_snapshot(page, sections, items)
    if entry.page_id != page.pk or any(
            change['field'] not in current or current[change['field']] != change['after']
            for change in entry.changes):
        raise ValueError('Later changes conflict with this revision. Review the current settings before restoring.')
    # Routes/publication changes need the release/redirect workflow rather than
    # restoring old URLs or indexing policy with a one-click action.
    protected = {'page.search_index_approved', 'page.slug', 'page.is_published', 'page.seo.public_path',
                 'page.seo.canonical_url', 'page.seo.alternate_urls',
                 'page.seo.index', 'page.seo.follow', 'page.seo.include_in_sitemap',
                 'page.seo.oai_search_bot', 'page.seo.gpt_bot', 'page.seo.google_extended'}
    if any(change['field'] in protected for change in entry.changes):
        raise ValueError('This revision changes routing, publication or crawl policy. Restore those fields through the SEO editor after reviewing their impact.')
    before_revision = editor_revision(page, sections, items)
    objects = {'page': page, **{f'section.{r.pk}': r for r in sections},
               **{f'item.{r.pk}': r for r in items}}
    touched = {}
    for change in entry.changes:
        key = change['field']
        prefix = 'page' if key.startswith('page.') else '.'.join(key.split('.')[:2])
        row = objects[prefix]
        field = key[len(prefix) + 1:]
        if prefix == 'page' and not field.startswith('seo.'):
            setattr(row, field, change['before'])
            touched.setdefault(prefix, set()).add(field)
        else:
            extra = deepcopy(row.extra or {})
            target = extra.setdefault('seo', {}) if field.startswith('seo.') else extra
            leaf = field.split('.')[-1]
            if change['before'] is None:
                target.pop(leaf, None)
            else:
                target[leaf] = change['before']
            row.extra = extra
            touched.setdefault(prefix, set()).add('extra')
    for prefix, fields in touched.items():
        objects[prefix].save(update_fields=[*fields, 'updated_at'])
    return record_change(page, actor, current, seo_snapshot(page, sections, items),
                         before_revision, editor_revision(page, sections, items), source=f"restore:{entry.pk}")
