"""Write MembershipAuditLog rows (staff access changes)."""

from memberships.models import MembershipAuditLog


def log_membership_action(action, *, actor=None, membership=None, email='', details=None):
    actor_id = getattr(actor, 'pk', None) if getattr(actor, 'is_authenticated', False) else None
    return MembershipAuditLog.objects.create(
        action=action,
        actor_id=actor_id,
        membership_id=getattr(membership, 'pk', None),
        target_email=email or (membership.user.email if membership is not None else ''),
        details=details or {},
    )
