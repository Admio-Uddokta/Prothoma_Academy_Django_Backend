from django.apps import AppConfig


class MCQsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.mcqs"
    # Preserve the existing Django migration and content-type label so the
    # application path can change without recreating production tables.
    label = "quizzes"
