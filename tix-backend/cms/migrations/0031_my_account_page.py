from django.db import migrations


def create_page(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    page, created = Page.objects.get_or_create(slug='my-account', defaults={
        'title': 'My Account', 'page_type': 'content', 'is_published': True,
        'extra': {'robots': 'noindex,nofollow'},
    })
    if not created:
        return
    sections = [
        ('hero', 'My Account', '', {'heading_tag': 'h1'}),
        ('profile', 'Personal Information', 'Manage your personal details.', {
            'fields': {'first_name': 'First Name', 'last_name': 'Last Name', 'email': 'Email',
                       'mobile': 'Mobile Phone', 'newsletter': 'Subscribe to our newsletter to receive exclusive offers'},
            'save_label': 'Save Changes', 'tab_label': 'My Profile'}),
        ('password', 'Change Password', 'Choose a strong password.', {
            'fields': {'current_password': 'Current Password', 'password': 'New Password', 'confirm_password': 'Confirm Password'},
            'save_label': 'Change Password'}),
        ('orders', 'My Orders', 'Your bookings and their latest status.', {
            'search_placeholder': 'Search Order ID', 'empty_message': 'You have no orders yet.',
            'columns': ['Order #', 'Event', 'Section', 'Quantity', 'Price', 'Transaction Date', 'Status']}),
        ('payment-methods', 'Payment Methods', 'Saved payment methods are not available yet.', {}),
    ]
    for index, (key, heading, body, extra) in enumerate(sections):
        Section.objects.create(page=page, key=key, heading=heading, body=body,
                               sort_order=(index + 1) * 10, extra=extra)


class Migration(migrations.Migration):
    dependencies = [('cms', '0030_more_tickets_nav_hub_href')]
    operations = [migrations.RunPython(create_page, migrations.RunPython.noop)]
