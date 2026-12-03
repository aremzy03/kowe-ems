"""A parent's own choice of channels (item 12g)."""


def channel_allowed(user, channel):
    """
    False when the recipient's guardian profile has turned this channel off.
    Staff and anyone without a guardian profile always get messages.
    """
    from academics.models import Guardian
    from communications.models import NotificationLog

    prefs = (
        Guardian.objects.filter(user_id=getattr(user, 'pk', None))
        .values('notify_email', 'notify_whatsapp')
        .first()
    )
    if prefs is None:
        return True
    if channel == NotificationLog.Channel.EMAIL:
        return prefs['notify_email']
    if channel == NotificationLog.Channel.WHATSAPP:
        return prefs['notify_whatsapp']
    return True
