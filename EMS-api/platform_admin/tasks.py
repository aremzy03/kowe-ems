"""Platform (public-schema) Celery tasks."""

from celery import shared_task
from django_tenants.utils import get_public_schema_name, schema_context


@shared_task(name='platform_admin.purge_stale_signups')
def purge_stale_signups():
    """Hourly: delete unfinished self-serve signups older than a day."""
    from platform_admin.signup import purge_stale_signups as purge

    with schema_context(get_public_schema_name()):
        return purge()
