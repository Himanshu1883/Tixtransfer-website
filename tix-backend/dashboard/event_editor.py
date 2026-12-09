"""Field groups for the existing event catalog form; saving stays in that form."""
from django.utils import timezone


def event_editor_context(form):
    specs = [
        ('details', 'Event details', 'The names customers see on cards, search, and the event page.', 'calendar',
         ('match_name', 'team_name_a', 'team_name_b')),
        ('schedule', 'Date & time', f'Times use {timezone.get_current_timezone_name()}. Leave the date label blank to use the event date.', 'calendar',
         ('match_date', 'match_time', 'event_date_formatted')),
        ('location', 'Venue & location', 'Keep the venue name, city, and country accurate.', 'location',
         ('stadium_name', 'city_name', 'country_name')),
        ('classification', 'Tournament & category', 'Help customers find this event in the right collection.', 'trophy',
         ('tournament_name', 'parent_category_name', 'category_name')),
        ('pricing', 'Price display', 'Set the starting price and currency shown in the catalog.', 'ticket',
         ('price_start_from', 'currency', 'price_with_symbol')),
    ]
    images = [('team_image_a', 'First team / performer'), ('team_image_b', 'Second team / performer'),
              ('stadium_image', 'Venue image'), ('bg_image', 'Card background')]
    return {
        'event_catalog_editor': True, 'dashboard_today': timezone.localdate(),
        'field_groups': [{'key':key, 'title':title, 'description':description, 'icon':icon,
                          'fields':[form[name] for name in names]} for key,title,description,icon,names in specs],
        'image_groups': [{'key':key, 'title':title, 'url':form[key],
                          'upload':form[key+'_upload'] if key+'_upload' in form.fields else None} for key,title in images],
    }
