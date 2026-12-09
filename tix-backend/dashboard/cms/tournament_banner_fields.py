"""Hero banner controls for tournament pages (both CMS section editors).

The banner's live facts (fixtures on sale, cheapest ticket, next match) come from the catalogue
(cms/pages/catalogs/tournament_banner.py). These fields set the copy around them and override the
season facts the catalogue can only estimate. Stored in the hero section's extra.
"""
import re

from django import forms
from django.utils.html import format_html

from cms.pages.catalogs.tournament_banner import (
    BANNER_STYLE_CLASSIC,
    BANNER_STYLE_STATS,
    DEFAULT_BANNER_COLOR,
    banner_color,
    banner_style,
    banner_trust_badges,
)

BANNER_FIELD_PREFIX = 'banner_'
TOURNAMENT_BANNER_FIELD_NAMES = (
    'banner_info_cards', 'banner_style', 'banner_season_label', 'banner_trust_badges', 'banner_show_stats', 'banner_season_fixtures',
    'banner_season_starts_on', 'banner_season_ends_on', 'banner_season_note', 'banner_color', 'banner_show_search',
)


def is_tournament_hero(page, section) -> bool:
    if not page or not section or not section.pk or (page.extra or {}).get('entity_kind') not in ('tournament', 'team'):
        return False
    if (page.extra or {}).get('entity_kind') == 'team':
        return ((section.extra or {}).get('template_key') or section.key) == 'hero'
    from cms.pages.catalogs.tournament_entity import tournament_section_template_key

    return tournament_section_template_key(section) == 'hero'


class TournamentBannerFieldsMixin:
    def _add_tournament_banner_fields(self) -> None:
        self.tournament_banner_enabled = is_tournament_hero(self.page, self.instance)
        if not self.tournament_banner_enabled:
            return
        extra = self.instance.extra or {}
        date_widget = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
        self.fields.update({
            'banner_info_cards': forms.JSONField(required=False, label='Hero info cards', initial=extra.get('info_cards'), widget=forms.Textarea(attrs={'rows': 4}), help_text='Array of {"source":"next_event","label":"Next match"}. Sources: next_event, tickets_from, upcoming_events, season, venues, cities. [] hides cards; blank restores defaults.'),
            'banner_style': forms.ChoiceField(
                required=False, label='Banner design', initial=banner_style(extra),
                widget=forms.RadioSelect(attrs={'class': 'banner-style-choice'}),
                choices=(
                    (BANNER_STYLE_STATS, format_html(
                        '<span><strong>New</strong><small>Season pill, trust badges and live stats panel</small></span>')),
                    (BANNER_STYLE_CLASSIC, format_html(
                        '<span><strong>Classic</strong><small>Full-width photo with the search bar</small></span>')),
                ),
                help_text='Switch back and forth at any time; the settings below are kept for the new design.',
            ),
            'banner_season_label': forms.CharField(
                required=False, max_length=80, label='Season label', initial=extra.get('season_label', ''),
                help_text='Pill above the title, e.g. "2026/27 season". Empty: worked out from the season dates.',
            ),
            'banner_trust_badges': forms.CharField(
                required=False, widget=forms.Textarea(attrs={'rows': 4}), label='Trust badges',
                initial='\n'.join(banner_trust_badges(extra)),
                help_text='One badge per line, shown under the title. Clear to hide the badges.',
            ),
            'banner_show_stats': forms.BooleanField(
                required=False, label='Show the stats panel', initial=extra.get('banner_show_stats') is not False,
                help_text='Fixtures on sale, cheapest ticket, next match and season dates, live from the catalogue.',
            ),
            'banner_season_fixtures': forms.IntegerField(
                required=False, min_value=1, max_value=5000, label='Fixtures this season',
                initial=extra.get('season_fixtures') or None,
                help_text='"of 380 this season". Empty: the catalogue\'s match total for this tournament.',
            ),
            'banner_season_starts_on': forms.DateField(
                required=False, widget=date_widget, label='Season starts', initial=extra.get('season_starts_on') or None,
                help_text='Empty: the current edition\'s dates, else the first and last catalogue fixtures.',
            ),
            'banner_season_ends_on': forms.DateField(
                required=False, widget=date_widget, label='Season ends', initial=extra.get('season_ends_on') or None,
            ),
            'banner_season_note': forms.CharField(
                required=False, max_length=120, label='Season note', initial=extra.get('season_note', ''),
                help_text='Under the season dates, e.g. "Matchweek 8 this weekend". Empty: matches in the next 7 days.',
            ),
            'banner_color': forms.CharField(
                required=False, max_length=7, label='Banner colour', initial=banner_color(extra),
                widget=forms.TextInput(attrs={'type': 'color'}),
                help_text=f'Background behind the pitch lines. Default: {DEFAULT_BANNER_COLOR}.',
            ),
            'banner_show_search': forms.BooleanField(
                required=False, label='Show the search bar', initial=extra.get('show_search') is True,
            ),
        })
        for name, field in self.fields.items():
            if name.startswith(BANNER_FIELD_PREFIX) and not isinstance(field.widget, (forms.CheckboxInput, forms.RadioSelect)):
                field.widget.attrs['class'] = 'input'

    def _clean_tournament_banner(self, cleaned: dict) -> None:
        if not getattr(self, 'tournament_banner_enabled', False):
            return
        cards = cleaned.get('banner_info_cards')
        if cards is not None and (not isinstance(cards, list) or any(not isinstance(card, dict) or card.get('source') not in ('next_event', 'tickets_from', 'upcoming_events', 'season', 'venues', 'cities') or not isinstance(card.get('label', ''), str) for card in cards)):
            self.add_error('banner_info_cards', 'Use an array of supported sources and text labels.')
        starts_on, ends_on = cleaned.get('banner_season_starts_on'), cleaned.get('banner_season_ends_on')
        if starts_on and ends_on and ends_on < starts_on:
            self.add_error('banner_season_ends_on', 'The season must end on or after its start.')
        color = (cleaned.get('banner_color') or '').strip()
        if color and not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            self.add_error('banner_color', 'Enter a colour like #2d0f45.')

    def _apply_tournament_banner(self, extra: dict) -> dict:
        if not getattr(self, 'tournament_banner_enabled', False):
            return extra
        cleaned = self.cleaned_data
        if 'banner_info_cards' in self.data:
            if cleaned.get('banner_info_cards') is None:
                extra.pop('info_cards', None)
            else:
                extra['info_cards'] = cleaned['banner_info_cards']
        starts_on, ends_on = cleaned.get('banner_season_starts_on'), cleaned.get('banner_season_ends_on')
        extra.update(
            banner_style=cleaned.get('banner_style') or BANNER_STYLE_STATS,
            season_label=(cleaned.get('banner_season_label') or '').strip(),
            trust_badges=[line.strip() for line in (cleaned.get('banner_trust_badges') or '').splitlines() if line.strip()],
            banner_show_stats=bool(cleaned.get('banner_show_stats')),
            season_fixtures=cleaned.get('banner_season_fixtures') or None,
            season_starts_on=starts_on.isoformat() if starts_on else '',
            season_ends_on=ends_on.isoformat() if ends_on else '',
            season_note=(cleaned.get('banner_season_note') or '').strip(),
            show_search=bool(cleaned.get('banner_show_search')),
            banner_color=(cleaned.get('banner_color') or '').strip().lower(),
        )
        return extra
