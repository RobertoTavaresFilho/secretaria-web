from django.contrib.sessions.models import Session
from django.utils import timezone


def revoke_user_sessions(user):
    """Delete active database sessions belonging to a user before issuing a new one."""
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        try:
            data = session.get_decoded()
        except (TypeError, ValueError):
            continue
        if data.get("_auth_user_id") == str(user.pk):
            session.delete()
