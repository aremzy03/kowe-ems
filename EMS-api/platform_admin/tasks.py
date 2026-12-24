"""Platform (public-schema) Celery tasks."""

from celery import shared_task
from django_tenants.utils import get_public_schema_name, schema_context


@shared_task(name='platform_admin.purge_stale_signups')
def purge_stale_signups():
    """Hourly: delete unfinished self-serve signups older than a day."""
    from platform_admin.signup import purge_stale_signups as purge

    with schema_context(get_public_schema_name()):
        return purge()


@shared_task(name='platform_admin.run_retention')
def run_retention():
    """Nightly: delete what is past its period in the privacy policy."""
    from platform_admin.retention import run

    return run()


@shared_task(name='platform_admin.provision_self_serve_school')
def provision_self_serve_school(signup_id):
    """Create a self-serve school (EMS-Self-Serve-Signup-Playbook.md, D6)."""
    from platform_admin.signup import provision

    with schema_context(get_public_schema_name()):
        provision(signup_id)
