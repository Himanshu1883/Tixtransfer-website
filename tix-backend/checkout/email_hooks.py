"""Keep orders in step with their emails (connected in CheckoutConfig.ready): every delivery
attempt goes into the order history, and a tickets email updates its delivery's state."""

from __future__ import annotations

from django.utils import timezone

from checkout.models import BookingDelivery, BookingEvent
from notifications.models import EmailMessage


def on_email_status(sender, message: EmailMessage, **kwargs) -> None:
    if message.booking_id:
        if message.status == EmailMessage.STATUS_SENT:
            BookingEvent.objects.create(booking_id=message.booking_id, kind='email_sent',
                                        message=f'Email "{message.subject}" sent.'[:500],
                                        data={'to': message.to, 'email_id': message.pk})
        else:
            retry = ' Retrying automatically.' if message.status == EmailMessage.STATUS_RETRYING else ''
            BookingEvent.objects.create(booking_id=message.booking_id, kind='email_failed',
                                        message=f'"{message.subject}" could not be sent: {message.last_error}{retry}'[:500],
                                        data={'email_id': message.pk})
    if message.ref.startswith('delivery:') and message.key == 'order.tickets':
        delivery_id = message.ref.split(':', 1)[1]
        if message.status == EmailMessage.STATUS_SENT:
            BookingDelivery.objects.filter(pk=delivery_id).update(emailed_at=timezone.now(), email_error='')
        else:
            BookingDelivery.objects.filter(pk=delivery_id, emailed_at__isnull=True).update(email_error=message.last_error)
