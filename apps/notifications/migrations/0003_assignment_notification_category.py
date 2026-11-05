from django.db import migrations, models


CATEGORY_CHOICES = [
    ("payment", "Payment"),
    ("system", "System"),
    ("academic", "Academic"),
    ("course", "Course"),
    ("assessment", "Assessment"),
    ("assignment", "Assignment"),
    ("certificate", "Certificate"),
    ("announcement", "Announcement"),
    ("general", "General"),
]


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0002_notification_category_announcement_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="notification",
            name="category",
            field=models.CharField(
                choices=CATEGORY_CHOICES,
                db_index=True,
                default="system",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="announcement",
            name="category",
            field=models.CharField(
                choices=CATEGORY_CHOICES,
                default="general",
                help_text="Category of announcement",
                max_length=50,
            ),
        ),
    ]
