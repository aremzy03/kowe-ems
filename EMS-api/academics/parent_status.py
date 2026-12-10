"""
Parent-link status for a student, as the admin student list shows it.

- ``linked``: a parent account is linked (a guardian with a user), so a
  parent can see results and fees.
- ``pending``: a guardian contact is on file but no parent has signed up
  and redeemed the linking code yet.
- ``none``: no guardian on record at all.
"""

from django.db.models import Case, CharField, Exists, OuterRef, Value, When

from academics.models import StudentGuardianLink

LINKED = 'linked'
PENDING = 'pending'
NONE = 'none'
PARENT_STATUSES = (LINKED, PENDING, NONE)


def annotate_parent_status(qs):
    links = StudentGuardianLink.objects.filter(student=OuterRef('pk'))
    return qs.annotate(
        parent_status=Case(
            When(Exists(links.filter(guardian__user__isnull=False)), then=Value(LINKED)),
            When(Exists(links), then=Value(PENDING)),
            default=Value(NONE),
            output_field=CharField(),
        )
    )


def parent_status_for(student):
    links = StudentGuardianLink.objects.filter(student=student)
    if links.filter(guardian__user__isnull=False).exists():
        return LINKED
    if links.exists():
        return PENDING
    return NONE
