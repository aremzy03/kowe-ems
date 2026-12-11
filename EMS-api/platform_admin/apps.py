from django.apps import AppConfig


class PlatformAdminConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'platform_admin'
    verbose_name = 'Platform admin'

    def ready(self):
        # PostHog setup lives here because platform_admin is a shared app
        # that every process (web, workers, manage.py) loads.
        from config.analytics import init_posthog

        init_posthog()
