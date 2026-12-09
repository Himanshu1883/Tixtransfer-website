from django.contrib import admin

from cms.models import LocaleString, NavItem, NavMenu, PageSection, SectionItem, SiteLocale, SitePage


class NavItemInline(admin.TabularInline):
    model = NavItem
    extra = 0


class NavMenuInline(admin.TabularInline):
    model = NavMenu
    extra = 0


class SectionItemInline(admin.TabularInline):
    model = SectionItem
    extra = 0


class PageSectionInline(admin.TabularInline):
    model = PageSection
    extra = 0


@admin.register(SitePage)
class SitePageAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug', 'page_type', 'is_published', 'updated_at')
    prepopulated_fields = {'slug': ('title',)}
    inlines = [NavMenuInline, PageSectionInline]


@admin.register(NavMenu)
class NavMenuAdmin(admin.ModelAdmin):
    list_display = ('label', 'key', 'page', 'sort_order', 'is_visible')
    inlines = [NavItemInline]


@admin.register(PageSection)
class PageSectionAdmin(admin.ModelAdmin):
    list_display = ('heading', 'key', 'page', 'sort_order', 'is_visible')
    inlines = [SectionItemInline]


@admin.register(SiteLocale)
class SiteLocaleAdmin(admin.ModelAdmin):
    list_display = ('label', 'code', 'direction', 'is_default', 'is_active', 'sort_order')
    list_editable = ('is_active', 'sort_order')
    ordering = ('sort_order', 'code')


@admin.register(LocaleString)
class LocaleStringAdmin(admin.ModelAdmin):
    list_display = ('object_type', 'object_id', 'field_name', 'locale', 'value_preview', 'updated_at')
    list_filter = ('locale', 'object_type', 'field_name')
    search_fields = ('object_id', 'value')

    @admin.display(description='Value')
    def value_preview(self, obj: LocaleString) -> str:
        text = obj.value or ''
        return text if len(text) <= 80 else f'{text[:77]}...'
