from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("student_dashboard", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="studentprofile",
            name="address",
            field=models.TextField(blank=True, default=""),
        ),
    ]
