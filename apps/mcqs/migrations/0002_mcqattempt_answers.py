from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="mcqattempt",
            name="answers",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
