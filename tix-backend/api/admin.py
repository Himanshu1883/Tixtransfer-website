from django.contrib import admin

from .models import Category, City, Country, Event, Performer, TicketRequest, Tournament, User, Venue


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('email', 'name', 'role', 'is_active')
    search_fields = ('email', 'name')


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent', 'encrypted_id')
    search_fields = ('name',)
    list_filter = ('parent',)


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = ('tournament_name', 'category_name', 'parent_category_name', 'total_match')
    search_fields = ('tournament_name', 'tournament_id')


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('match_name', 'match_date', 'tournament_name', 'city_name')
    search_fields = ('match_name', 'event_id')


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ('name', 'city_name', 'country_name', 'image_locked')
    search_fields = ('name', 'venue_id')
    list_filter = ('image_locked',)


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_published', 'sort_order', 'image_locked')
    search_fields = ('name', 'slug')
    list_filter = ('is_published', 'image_locked')


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_published', 'sort_order', 'image_locked')
    search_fields = ('name', 'slug')
    list_filter = ('is_published', 'image_locked')


@admin.register(Performer)
class PerformerAdmin(admin.ModelAdmin):
    list_display = ('name', 'performer_id', 'name_locked', 'image_locked')
    search_fields = ('name',)
    list_filter = ('name_locked', 'image_locked')


@admin.register(TicketRequest)
class TicketRequestAdmin(admin.ModelAdmin):
    list_display = ('event_name', 'email', 'quantity', 'event_date', 'created_at')
    search_fields = ('event_name', 'email', 'full_name')
    list_filter = ('store_id', 'locale')
    readonly_fields = ('created_at',)
