from django.apps import AppConfig


class TradeConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "trade"
    verbose_name = "B2B trade"

    def ready(self):
        from .privacy import connect
        connect()
