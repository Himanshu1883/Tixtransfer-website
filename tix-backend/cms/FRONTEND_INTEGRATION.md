# Backend → storefront integration handoff

Updated 21 October 2026. Backend-only changes; no storefront files were modified in this pass.
This document describes available contracts and work still required. It is not a production
release certificate. `cms/README.md` contains backend operational commands and verification status.

## 1. Requests and compatibility

Use the configured API origin, not a hardcoded sandbox URL. Use the existing server-side
`x-api-key` configuration. Account APIs also require the customer's existing authentication;
an API key alone does not identify a customer. Never use an admin login for customer requests.

Public CMS endpoints normally return `{ "data": ... }`. Preserve `lang=en|ar`, currency,
filters and section/tab selection in cache keys. Handle non-2xx responses before reading `data`.
Keep private account/order responses outside public caches. Preserve existing API authentication,
CSRF/session behavior and routes.

### CMS pages with event sections

Preferred paths, all under `/api/cms/`:

| Page | Path |
|---|---|
| Homepage | `homepage/` |
| Football, music, sports, other hubs | `football-tickets/`, `music-show-tickets/`, `sports-tickets/`, `more-tickets/` |
| Tournament | `tournaments/<slug>/` |
| Team | `teams/<slug>/` |
| Artist / performer | `artists/<slug>/`, `performers/<slug>/` |
| Venue / stadium | `venues/<slug>/` |
| City / country | `cities/<slug>/`, `countries/<slug>/` |
| Sports category | `sports-categories/<slug>/` |
| Music/show category | `music-show-categories/<slug>/` |
| Generic CMS page | `pages/<slug>/` |

Pagination applies to eligible event sections that exist on the page. It does not turn every
section into an event list or expand a manually curated list into unrelated catalogue events.
Existing football-team/tournament aliases remain. Prefer the CMS paths above when consuming
CMS section data; do not infer a catalogue endpoint from a CMS slug.

## 2. Show more: follow the response links

Initial request example:

```http
GET /api/cms/tournaments/premier-league-tickets/?lang=en
x-api-key: <configured-api-key>
```

Read `data.events_pagination` for the selected event section, or `section.pagination` for another
section. For tabbed sections use `section.extra.pagination_by_tab[tab]` and `items_by_tab[tab]`.

```json
{
  "total": 47,
  "page": 1,
  "per_page": 20,
  "initial_count": 20,
  "load_more_count": 10,
  "offset": 0,
  "returned": 20,
  "has_next": true,
  "next_page": 2,
  "next_events": "/api/cms/tournaments/premier-league-tickets/?lang=en&events_page=2&events_per_page=10&events_section=upcoming-events&events_only=1"
}
```

This is an illustrative response; actual counts, tab names and section keys come from the API.

- Fetch the exact `next_events` link on Show more. It uses the lighter events-only response.
- Append `data.events` to the selected section. Do not replace the complete page with that response:
  `events_only=1` intentionally omits unrelated CMS copy and SEO.
- Event identity is `item.extra.entity_id`. Deduplicate by that identity within a section/tab.
- Keep a separate pagination state per section/tab. Disable Show more while its request is pending.
- Use `has_next` and `next_events === null` to stop. Do not calculate the next offset yourself.
- Page 1 uses the admin's `initial_count`. `events_per_page` controls subsequent windows. Therefore
  `events_page=1&events_per_page=10` can correctly return 20 initial events.
- Default initial/load-more counts are 20/20. Admin can change them in section event-display settings.
- Reset the list and pagination when locale, tab, currency or search/date/category filters change.
  Cancel or ignore responses from the previous selection.
- Invalid parameters return 400. A requested event page beyond the available results now returns
  404; page 1 of an empty catalogue remains a valid empty response. On 404 after data changed,
  refresh page 1 rather than displaying an endless loading state.
- Use the returned total for counts; do not use the length of a paginated array or scraped labels.

## 3. Prices, inventory and lifecycle

CMS event-card `extra` preserves existing price/availability fields and includes:

| Field | Handling |
|---|---|
| `inventory_snapshot_id`, `inventory_captured_at` | Snapshot identity and timestamp, nullable |
| `inventory_state` | `live`, `stale`, `unknown`, `sold_out`, or lifecycle state |
| `price_amount`, `price_currency` | Verified fee-inclusive price or null |
| `fees_included` | Only claim included fees when true |
| `ticket_count`, `listing_count` | Nullable; missing is not zero |
| `can_purchase` | Respect false; checkout independently validates live availability |

Do not overwrite these with scraped `price_start_from` values. Use one response/snapshot for visible
prices, text and structured data. `stale` needs visible freshness; `unknown` hides price/count claims;
`sold_out` uses the request-ticket state. Hide category tables with no rows. Never invent an offer,
zero price, review count, scarcity claim or unavailable venue/date.

Catalogue lifecycle data exposes `lifecycle`, `event_status`, `can_purchase`, current and previous
start dates. Live-module events include the corresponding status/notice/date fields. Display the
localized cancellation/postponement/rescheduling notice. Preserve occurrence identity when dates
change; separate fixtures remain separate events. Do not create a checkout CTA when purchase is
blocked. Season/edition metadata is supplemental; do not automatically rename titles or URLs.

`GET /api/cms/inventory-summaries/?ids=<comma-separated-event-ids>` supports 1–100 IDs and cached
snapshot reads. Do not independently refetch it to replace only the visible price while keeping
schema from another snapshot.

## 4. Ten live modules and initial HTML

`GET /api/cms/live-modules/?path=/premier-league-tickets&lang=en` returns
`data.page_id`, `locale`, `snapshot_key`, and `modules`. The SEO page endpoint also returns
`data.live_modules`. Use one fetched module payload for visible HTML and its JSON-LD.

Module kinds:

| Kind | Component |
|---|---|
| `ticket_card` | Ticket card |
| `fixture_list` | Upcoming fixtures |
| `category_prices` | Category price table |
| `smart_sentence` | Dynamic price sentence |
| `key_facts` | Key facts |
| `data_faq` | Data-driven FAQ |
| `season` | Season block |
| `update_log` | Editorial updates |
| `time_to_event` | Days to event |
| `related_events` | Related events |

Modules include `id`, `kind`, `mode`, `placement`, localized `title`/`body`, `events`, and `labels`.
Some also include `season`, `faq` and `schema`. An omitted module is intentionally unavailable;
do not insert a fallback with invented copy. Manual mode renders reviewed manual content.

Render important content in the initial server HTML, including no-JavaScript/Googlebot requests.
Do not emit module schema for a module the user cannot see. Do not duplicate Event/FAQ nodes from
multiple legacy components. Keep `snapshot_key` available for verification evidence.

## 5. Metadata, indexing and redirects

- `GET /api/cms/seo/page/?path=<storefront-path>&lang=en|ar`: render returned `seo` title,
  description, canonical, robots, link/meta tags and structured data. Respect section visibility,
  heading/anchor rules and snippet exclusions. `data: null` is not permission to invent metadata.
- `GET /api/cms/seo/site/`: supplies site/crawler policies and eligible sitemap pages/alternates.
- `GET /api/cms/seo/routing/`: enabled exact `source_path`, `destination_path`, `status_code` rules.

Apply redirects in the storefront server/proxy before rendering, with the actual 301/302 status.
A backend route record alone cannot redirect a browser on the separate storefront domain.
Keep redirects one hop and preserve the configured exact paths. Respect managed 410 behavior.

Bulk indexing changes are stored in backend page settings; the storefront must consume them in
initial metadata. Set `X-Robots-Tag` on storefront HTTP responses where appropriate, in addition
to correct meta robots. Setting that header on the JSON API alone does not deindex a website page.
Sandbox exclusion also needs deployment-level storefront configuration. Robots.txt blocking alone
is not a substitute for a crawlable `noindex` response.

## 6. English and Arabic

Fetch every CMS request with the selected `lang`. Render Arabic with `lang="ar"` and `dir="rtl"`.
Translate frontend-owned controls, loading/error messages, dates and count plurals too. Preserve
identifiers, URLs, customer names and booking references. Never use the English cached response
as the fallback for an Arabic request.

Backend editors are under **English & Arabic** (`/admin/cms/translations/`). Arabic candidates
have a separate coverage/review gate in Release readiness. Approved editorial copy is preserved
while English changes await review; current inventory continues updating independently. This does
not prove that the existing database has complete Arabic translations. Missing real content still
requires approved input and coverage verification.

### People and approved trust blocks

When a page has trust references, the CMS page response adds `data.trust`:

```json
{
  "author": {"id": 1, "name": "Contributor name", "bio": "Localized biography", "profile_url": ""},
  "reviewer": null,
  "blocks": [{"key": "delivery", "kind": "delivery", "version": 1,
              "body": "Approved localized wording", "approved_at": "2026-10-21T12:00:00+00:00"}]
}
```

Names remain unchanged. A missing Arabic biography is omitted rather than replaced with English.
Render only approved blocks returned for that locale. These blocks are plain reviewed content;
do not run them through an AI translator. Draft wording stays separate until approval.
Admin/Marketing use **People & trust content** to edit biographies, review bilingual wording and
attach references to a page. The approver and approval timestamp identify ownership/effective time.

## 7. Media

`GET /api/cms/media/<uuid>/` includes localized alt/caption fields, decorative state, dimensions
and `variants` (URL, width, height, content type and byte size). New raster uploads generate
WebP sizes and a JPEG fallback. Use `<picture>`/`srcset`, reserve width/height, and avoid lazy-loading
the primary above-the-fold image. Use placement-specific text where supplied; decorative images
have empty alt text. Existing assets are not silently reprocessed. Per-image-type size budgets and
all legacy placements still need completion/verification.

## 8. Analytics: do not mark complete from a measurement ID

The supplied measurement ID is `G-1WQSK0D87B`. It does not by itself implement module attribution,
confirmed purchase/refund tracking, transaction deduplication or reconciliation. Do not fire a
purchase merely from visiting a success URL. Do not send email, names, passwords or other customer
PII to analytics. Module/article attribution should not create indexable query URLs.

A complete attribution and backend purchase/refund delivery/reconciliation contract remains open;
do not invent a new backend endpoint from this handoff. Confirm consent behavior, GA4 property
access, event ownership and credentials with the analytics owner before enabling collection.

## 9. Integration acceptance checklist

For EN and AR, exercise at least:

1. Initial page + every Show more window: no gaps/duplicates, scoped totals, backend count edits,
   independent tabs, filter reset, empty results, invalid 400 and out-of-range 404.
2. Live/stale/missing/sold-out inventory and cancelled/postponed/rescheduled/ended occurrences.
   Compare visible prices and JSON-LD from the same snapshot.
3. All ten modules on a representative money page and article, in initial HTML and after navigation.
4. Metadata updates, noindex/snippet controls, canonical/alternates, sitemap exclusions and real HTTP
   redirects. Test old and new slug in both locales.
5. Arabic approved copy, later English edits, new untranslated fields, translated controls,
   trust blocks and no English fallback. Check desktop and mobile RTL.
6. Responsive images, reserved dimensions, main-image priority and decorative alt behavior.
7. Existing login, customer ownership, orders and checkout regression flows.

The PDF's complete AT-01–AT-30 suite must still be demonstrated against the integrated storefront
and deployment. Passing backend tests alone does not satisfy Googlebot, consent, analytics,
provider capacity, backups or disaster recovery acceptance.


## Arabic display integration (21 October 2026)

For every `/ar/` storefront route, send `lang=ar` on the page, navigation, footer,
search, SEO, live-module and subsequent event-pagination requests. Include locale in
server and client cache keys. Keep the original slug and identifiers; a language
switch changes the locale prefix and query parameter, not the catalogue identity.

All entity-detail page types now provide editable defaults in `data.extra.labels`.
Use these keys instead of hardcoded English in the shared event-list component:

| UI element | API label key |
|---|---|
| Team / Location / Date | `events_filter_team` / `events_filter_location` / `events_filter_date` |
| List / Cards | `events_view_list` / `events_view_cards` |
| Request Ticket / Buy tickets | `event_request_ticket` / `event_buy_tickets` |
| Show more / no results | `events_show_more` / `events_no_match` |
| Starting from | `event_price_label` |

Use `section.heading`, `section.subheading`, `item.title`, and the localized
`item.extra.venue`, `city_name`, `country_name`, `seat_categories[].category_name`.
Do not reconstruct titles or locations from English catalogue objects. Use the
returned section content for headings such as “Upcoming La Liga Matches”.

Machine timestamps such as `match_date` remain ISO 8601. When the browser constructs
its own weekday/month labels, format them with `Intl.DateTimeFormat('ar', options)`
and the agreed event timezone. Use `en` on English routes. The API also translates
its existing human-readable `extra.date`; never parse that display string to obtain
the actual event time. Keep currency codes and booking references unchanged.

Backend changes alone cannot replace English literals or English date formatting
already built into the storefront. Verify a direct page load, language switch,
Show more and filters on La Liga, Champions League, a team, venue, city and country.
Missing editorial translations remain in the seed coverage report; they must be
supplied and approved before claiming full Arabic coverage.

## Event filters and view controls (22 October 2026)

Every recognized event section now returns `section.extra.event_controls` on full CMS
page responses **and** `events_only=1` responses. This applies to tournament, team,
venue, city, country, artist, category, homepage and generic CMS pages with event sections.
It is additive: existing `extra.labels`, event arrays, filter parameters and pagination remain.

Editors open a page's event section and use **Event filters & views** (the **Display**
tab in the tabbed section editor). Both Admin and Marketing can configure:

- Show/hide Date, Location and Team filters; hide all filters if desired.
- Order controls using lower numbers first.
- English/Arabic labels and filter search placeholders side by side.
- Enable Cards/List and choose an enabled default view. At least one view is required.

These are supported catalogue filter types, not arbitrary labels with invented filtering
semantics. Enabling an additional filter type requires backend and frontend implementation.
Settings apply to the edited section, so separate sections/pages can have different toolbars.

Example `lang=ar` response:

```json
{
  "event_controls": {
    "filters": [
      {"key":"date","label":"التاريخ","icon":"calendar","search_placeholder":"ابحث عن الأشهر…","query_params":["date_from","date_to"]},
      {"key":"location","label":"الموقع","icon":"map-pin","search_placeholder":"ابحث عن المدن أو الملاعب…","query_params":["location"]},
      {"key":"team","label":"الفريق","icon":"star","search_placeholder":"ابحث عن الفرق…","query_params":["team","team_id"]}
    ],
    "views": [
      {"key":"cards","label":"بطاقات","icon":"layout-grid"},
      {"key":"list","label":"قائمة","icon":"list"}
    ],
    "default_view":"list"
  }
}
```

**Frontend integration:** render the ordered returned arrays; disabled controls are absent.
Use `key` for behavior and the returned `label`/`search_placeholder` for text. Initialize
view state from `default_view`; if the current view is removed, switch to an enabled view.
An empty filters array means no filter controls. Do not restore hidden controls with
hardcoded defaults. Keep a backward-compatible fallback only when `event_controls` is absent.

Filter the complete catalogue using existing query parameters, then reset event pagination
when filters change. Date values are ISO dates (`date_from`, `date_to`), independent of
translated labels. `team_id` uses a catalogue ID; `team`/`location` use catalogue search values,
not a translated UI label. Multiple `query_params` list supported alternatives/bounds,
not an instruction to send the same value for every parameter. Parameter names and IDs
are never translated. Hiding a control affects presentation, not authorization of filter
query parameters. Keep `lang` on all pagination requests.

The current frontend `EventsViewToggle`/`CategoryEventsFilters` reads page-level labels
only under `UiLabelsProvider`; otherwise it falls back to built-in text. Its Date/Location
visibility and Team condition are currently frontend code. The frontend developer must wire
this new section-level contract into both shared event-list implementations. No storefront
files were changed by this backend task.

### Arabic release seed and verification (22 October 2026)

The bundled Arabic data now includes Premier League editorial sections and FAQs,
shared interface/seat/venue labels, and additional exact-source pairs recovered from
an existing bilingual export. Generated match-title copies are excluded from the
recovered pack so current catalogue name translations remain authoritative.
This is an **all-stored-pages seed**, not a claim that every source string has a
translation. Unknown text stays in the coverage report; the release gate must fail
until it is translated.

Run from the backend checkout, with its virtual environment active. A dry run reads
the database selected by the server configuration and writes only the local report:

```bash
python manage.py fill_missing_arabic \
  --repair-incomplete \
  --report /tmp/arabic-preview.json
```

After reviewing that report, apply on the intended server using the email of an
existing active Admin or Marketing user for audit attribution:

```bash
python manage.py fill_missing_arabic \
  --apply --repair-incomplete \
  --actor-email admin@1boxoffice.com \
  --report /tmp/arabic-applied.json \
  --export-translations /tmp/arabic-portable-seed.json \
  --fail-on-missing
```

`--fail-on-missing` may exit nonzero **after valid translations have been saved**.
Inspect `unmatched`, `rejected`, `conflicts`, `page_coverage`, `shared` and
`cache_invalidation` in the report. A completed process is not necessarily complete
Arabic coverage. Rerunning is safe: complete saved Arabic and intentionally blank
fields are preserved. `--repair-incomplete` explicitly allows replacing saved
Arabic containing Latin prose with a complete, QA-valid translation of the current
English source. Omit the option to fill only missing fields. No schema migration is
required, and the command makes no paid translation API calls.

English stays on its current records; Arabic remains in `LocaleString` using the
existing object/field keys and `display_extra` paths. There is no duplicate catalogue
or second page tree. Writes are batched, attributed in audit logs and checked against
current revisions. URLs, identifiers, customer names, currency codes, numeric prices,
placeholders and HTML link attributes remain unchanged. Existing approved Arabic
releases become stale and must be reviewed/republished through the existing Arabic
publication workflow; the seed does not bypass approval or publish drafts.

A portable file can be reused on another environment without relying on numeric IDs:

```bash
python manage.py fill_missing_arabic \
  --translations /path/to/arabic-portable-seed.json \
  --apply --repair-incomplete --actor-email admin@1boxoffice.com \
  --report /tmp/arabic-import.json --fail-on-missing
```

For public API verification (no database connection), use:

```bash
python scripts/audit_cms_arabic.py \
  --base-url https://sandbox-api.1boxoffice.com/api/cms \
  --output /tmp/cms-arabic-audit
```

The key is requested securely or read from `CMS_API_KEY`; it is never written into
reports. The audit checks the public GET route registry and discovers page candidates
from directory/navigation/SEO links, requests `lang=ar`, and compares problematic
fields with `lang=en`. Private account routes and all write operations are excluded.
This cannot enumerate unpublished database pages; use the seed's database report for
those. Discovery can reveal unregistered links (404), which require separate review.

It runs sequentially by default, checkpoints, and stops after three consecutive
access/server/network failures. `--resume` continues an interrupted audit;
`--max-pages N` deliberately limits it and reports remaining routes. Reports contain
failed requests and untested routes, so a partial run cannot pass. After deploying or
importing translations, use a **new output directory** for fresh release evidence.
An English-looking protocol code or `{placeholder}` is not untranslated prose.

Frontend requirements remain: send `lang=ar` on every CMS, search and pagination
request; render the returned headings, bodies, blocks, labels and event controls;
include locale in frontend cache keys; format display dates in Arabic; and avoid
hardcoded English fallbacks on Arabic routes. The backend audit cannot verify text
that exists only in a frontend component. These changes do not modify the storefront.

### All-section seed expansion

`common_sections.json` adds shared purchase, delivery, guarantee, seating and venue
copy. `generated_templates.json` contains explicit EN/AR equivalents for generated
event descriptions, event session labels, tournament headings and ticket titles.
Templates render only when each captured display value has an Arabic equivalent
(or is a preserved numeric value/code). They do not translate arbitrary editorial
paragraphs or substitute a generic paragraph for missing content. The same resolver
is used by the API and the seed, so new pages using these templates can also be
seeded without adding their database IDs to a fixture file.

Dictionary table rows (`rows[].cells[]`), string tab arrays and custom `*_message`
fields now participate in bilingual editing, seeding and public payload auditing.
The seed writes these translations to the existing `display_extra` paths; the
English JSON, links, IDs and prices remain intact. Olympic session codes such as
`BKB01` stay unchanged in translated labels.

The offline all-page export is an exact-source translation dictionary, not a
replacement for a fresh database coverage report. Its page inventory is based on
the saved 21 October audit; pages or text added later must be checked by running
`fill_missing_arabic --repair-incomplete --report ... --fail-on-missing` against the
intended server (omit `--apply` for a read-only check). Unknown editorial copy
remains reported, and must be translated before a complete Arabic release.

### Follow-up to the server Arabic seed report

The 22 October server report contains 3,606 pages and 159,783 distinct unmatched
source texts (291,463 field occurrences). This is a newer inventory than the
offline snapshot used for the first export. The updated portable seed includes
additional recurring fixture/table/checkout headings and corrected translations
for the number/date rejection sources. It remains incomplete; no claim of full
coverage follows from a successful import.

Run the same command using the committed file:

```bash
python manage.py fill_missing_arabic \
  --translations cms/locale_data/ar/arabic-all-cms-seed.json \
  --apply --repair-incomplete \
  --actor-email admin@1boxoffice.com \
  --report /tmp/arabic-seed-report-v2.json --fail-on-missing
```

The report now includes `source.supplied_pairs`, `source.translations_sha256`,
`source.effective_pairs`, unique unmatched/rejected source counts, and unmatched
occurrences grouped by page type. Field rejections include `candidate_arabic`
so numbers/dates can be compared without guessing what the resolver returned.

Tournament bracket slots such as `2B` are identifiers. They remain unchanged in
API display text. With `--repair-incomplete`, incorrect saved prose for a standalone
bracket slot is restored to the exact English identifier and audited; explicit
blank overrides remain untouched. Arabic validation still rejects changing a slot
from `2B` to `2C`, changing dates/prices, or copying untranslated English prose.
No database migration or frontend change is needed for this follow-up.

### Arabic homepage tab grouping fix

The public response now keeps section `extra.tabs`, item `extra.tab`/`extra.tabs`,
and `extra.items_by_tab` keys aligned after localization. For `lang=ar`, use the
returned Arabic tab labels to select groups; English responses retain English
labels. Entity IDs, URLs, prices and tab membership remain unchanged. This applies
to homepage and standalone tabbed CMS sections, including editor-defined Arabic
tab labels. Empty tabs remain empty. No migration or translation seed is needed.

Deploy the backend and restart its workers. The CMS payload cache namespace has
been bumped so previously cached incompatible tab groups are rebuilt. Revalidate
any independently cached storefront homepage responses after deployment.

The storefront currently hardcodes “No events available right now.” and “No
popular competitions available right now.” These genuine empty-state messages
still need frontend localization; this backend fix restores the missing cards.

### Arabic seed: Sell Tickets, Venues and Cities (2026-10-23)

`cms/locale_data/ar/sell-venues-cities-seed.json` contains 456 exact source-to-Arabic
pairs prepared from the EN/AR sandbox CMS responses for the three directory/form
pages. Coverage includes page/SEO copy, headings, benefits, FAQs, seller field
labels/options, individual/business headings, search hints, seating-table cells,
footnotes and directory names returned by those responses. `/venues` was requested
twice; it is seeded once. This pack does not claim coverage of every linked venue
or city detail page, or newly added editorial text.

Run from the backend repository after deploying these changes:

```bash
python manage.py fill_missing_arabic \
  --translations cms/locale_data/ar/sell-venues-cities-seed.json \
  --page-slug sell-tickets --page-slug venues --page-slug cities \
  --include-supplied-shared \
  --apply --repair-incomplete \
  --actor-email admin@1boxoffice.com \
  --report /tmp/arabic-sell-venues-cities-report.json \
  --fail-on-missing
```

Omit `--apply` to preview. `--page-slug` selects only these pages using portable
slugs; an unknown slug fails before any writes. `--include-supplied-shared` also
imports only the supplied pack's shared display/name pairs for generated directory
content. Those shared pairs can also translate identical text elsewhere. It does
not run the entire bundled shared import. Existing complete Arabic and intentional
blank overrides are preserved; incomplete Latin translations can be repaired.
English records and protected values remain unchanged. Rerunning is idempotent,
writes are audited, and the normal cache invalidation runs once after the import.
No migration is required. Approved Arabic releases still need review/publication
through the existing workflow; the import does not approve drafts.

The response translator and bilingual editor now recognize `extra.intro`,
`business_heading`, `individual_heading`, `footer` copy and `table.rows` with a
`columns` array. Form `fields[].name` values stay unchanged: the live Arabic API
previously returned translated keys for `address` and `country`. Form labels,
option labels and tab labels translate; `name`, `type`, option/tab `value`, required
flags, endpoints and HTTP methods do not. Frontend should continue submitting the
unchanged field names and consume the API's labels/headings. Any hardcoded frontend
fallback or accessibility label still requires frontend localization; no frontend
files were changed here.

### Sitewide Arabic follow-up — 23 October 2026

`cms/locale_data/ar/sitewide-followup-seed.json` adds 1,264 exact EN/AR pairs
for homepage, About Us, Contact Us, FAQs, football teams, football/tournament hubs,
music, sports, request-ticket, order tracking, blog, artist, country and support
copy. It is loaded by the common response translator and `fill_missing_arabic`.
Generated Olympic labels retain their session codes, and currency names now pass
through the shared Arabic lookup without changing codes or rates. Existing
`sell-venues-cities-seed.json` translations remain included.

Run from the backend repository on the intended server. All stored CMS pages are
included by default, so shared copy is repaired wherever the exact source occurs:

```bash
python manage.py fill_missing_arabic \
  --translations cms/locale_data/ar/sitewide-followup-seed.json \
  --include-supplied-shared \
  --apply --repair-incomplete \
  --actor-email admin@1boxoffice.com \
  --report /tmp/arabic-sitewide-report.json \
  --fail-on-missing
```

Omit `--apply` for a dry run. This adds prepared translations; it does **not** mean
that all unique editorial text in every detail page is translated. A nonzero exit
with `coverage_complete: false` means the report still contains unresolved text,
even if valid translations were saved. Complete Arabic and intentional empty
values are preserved. No production database was modified during preparation.
Review and republish any previously approved Arabic releases marked stale by the
import. Deploy the backend code as well as the seed: the form identifier and
currency response fixes require the code changes.

Isolated tests imported **20 complete English root-page API snapshots** and
verified their Arabic responses: **4,602 CMS fields**, **2,377 shared records**,
no remaining English display fields in those snapshots, unchanged English and
identifiers, and zero writes on rerun. This is local verification, not proof of a
completed live release. The coverage inventory is in
`docs/reports/arabic-coverage-2026-10-23.json`; unvisited/detail pages are not marked
complete. Navigation still contains ambiguous records (`abc`, `stranger, London`)
that need source-content correction. The social brand `X` stays unchanged.

After deployment/import, audit the full page inventory rather than relying only
on navigation links. The seed report supplies pages that are not linked in menus:

```bash
python scripts/audit_cms_arabic.py \
  --base-url https://sandbox-api.1boxoffice.com/api/cms \
  --inventory /tmp/arabic-sitewide-report.json \
  --output /tmp/cms-arabic-after-release \
  --workers 3
```

The key is prompted securely. The command is read-only and resumable with
`--resume`; use a fresh output directory after any new deployment/import. A page
limit explicitly reports incomplete coverage. The crawler follows actual public
links and no longer treats section/item slugs as page URLs.

Frontend handoff: use CMS display labels with `lang=ar` on every request, including
pagination and currency menus. Both form declarations (`fields: ["email", ...]`
and `fields: [{"name": "country", "type": "country", ...}]`) retain API parameter
names; use the separate translated labels for display. Preserve locale-aware
cache keys, Arabic date formatting and RTL layout. Hardcoded frontend strings
are outside the backend response/seed and still require frontend verification.
