from django.db import migrations


def populate(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Item = apps.get_model('cms', 'SectionItem')
    page, _ = Page.objects.get_or_create(slug='my-account', defaults={
        'title': 'My Account', 'page_type': 'content', 'is_published': True,
        'extra': {'robots': 'noindex,nofollow'},
    })
    sections = {
        'account-navigation': ('Account navigation', '', [
            ('profile', 'My Profile', '', '#profile'), ('orders', 'My Orders', '', '#orders'),
            ('password', 'Change Password', '', '#password'),
            ('payment-methods', 'Payment Methods', '', '#payment-methods'), ('logout', 'Log out', '', '')]),
        'account-summary': ('Order summary', '', [
            ('total', 'Total orders', '', ''), ('pending', 'In progress', '', ''), ('delivered', 'Delivered', '', '')]),
        'account-promotion': ('Good tickets. Greater memories.', '', []),
        'profile': ('Personal Information', 'Manage your personal details and keep your information up to date.', [
            ('edit', 'Edit Profile', '', ''), ('email-help', 'Your sign-in email cannot be changed here.', '', ''),
            ('newsletter', 'Newsletter', 'Subscribe to our newsletter to receive exclusive offers, new events and updates.', ''),
            ('save', 'Save Changes', '', ''), ('saved', 'Profile updated.', '', '')]),
        'password': ('Change Password', 'Choose a strong password to keep your account secure.', [
            ('current-placeholder', 'Enter your current password', '', ''), ('new-placeholder', 'Enter a new password', '', ''),
            ('confirm-placeholder', 'Confirm your new password', '', ''), ('saved', 'Password changed.', '', '')]),
        'password-tips': ('Password Tips', 'Use a strong, unique password. Avoid reusing a password from another site.', [
            ('length', 'At least 8 characters', '', ''), ('number', 'Include a number', '', ''),
            ('symbol', 'Include a symbol', '', ''), ('case', 'Mix upper and lower case', '', '')]),
        'orders': ('My Orders', 'Your bookings and their latest status.', [
            ('search', 'Search by Order ID', '', ''), ('date-from', 'From', '', ''), ('date-to', 'To', '', ''),
            ('view', 'View', '', ''), ('actions', 'Actions', '', ''),
            ('download', 'Download History', '', ''), ('empty', 'You have no orders yet.', '', '')]),
        'email-verification': ('Verify your email', 'Your email is not verified. Verify your email first to view all your orders.', [
            ('send', 'Send verification code', '', ''), ('code', 'Verification code', '', ''),
            ('verify', 'Verify email', '', ''), ('resend', 'Resend code', '', ''), ('success', 'Email verified.', '', '')]),
        'payment-methods': ('Payment Methods', 'Manage your saved payment methods for faster checkout.', [
            ('empty', 'No cards linked yet', 'Add a payment method to make checkout faster and easier.', ''),
            ('add', 'Add Payment Method', '', ''), ('cancel', 'Cancel', '', ''),
            ('remove-confirm', 'Remove this payment method?', '', ''), ('default', 'Default', '', '')]),
    }
    for index, (key, (heading, body, items)) in enumerate(sections.items()):
        section, _ = Section.objects.get_or_create(page=page, key=key, defaults={
            'heading': heading, 'body': body, 'sort_order': (index + 1) * 10,
        })
        if key == 'account-promotion':
            if not section.cta_label:
                section.cta_label = 'Explore upcoming events'
                section.cta_href = '/events'
                section.save(update_fields=['cta_label', 'cta_href'])
        for i, (item_key, title, item_body, href) in enumerate(items):
            extra = {'content_key': item_key}
            if key == 'account-summary':
                extra['count_key'] = 'all' if item_key == 'total' else item_key
            if key == 'orders' and item_key == 'download':
                extra['requires_frontend_export'] = True
            Item.objects.get_or_create(section=section, slug=f'account-{key}-{item_key}', defaults={
                'title': title, 'body': item_body, 'href': href, 'sort_order': (i + 1) * 10, 'extra': extra,
            })


class Migration(migrations.Migration):
    dependencies = [('cms', '0032_account_card_copy')]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
