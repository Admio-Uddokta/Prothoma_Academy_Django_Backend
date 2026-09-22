from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("student_dashboard", "0004_alter_pointtransaction_activity_type"),
    ]

    operations = [
        migrations.RenameField(
            model_name="dailylearningactivity",
            old_name="quizzes_attempted",
            new_name="mcqs_attempted",
        ),
    ]
