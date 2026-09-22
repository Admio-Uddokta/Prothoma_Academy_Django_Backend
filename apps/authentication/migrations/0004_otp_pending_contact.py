from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("authentication", "0003_userstreak_current_login_streak_days_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="otp",
            name="pending_contact",
            field=models.CharField(blank=True, default="", max_length=254),
        ),
    ]
