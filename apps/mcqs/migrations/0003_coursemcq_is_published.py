from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("quizzes", "0002_coursecq_mode_coursecq_pass_score_coursemcq_mode_and_more"),
    ]

    operations = [
        migrations.RenameField(
            model_name="coursemcq",
            old_name="is_active",
            new_name="is_published",
        ),
    ]
