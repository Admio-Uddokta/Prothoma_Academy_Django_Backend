from django.db import migrations, models


def mark_existing_submissions(apps, schema_editor):
    MCQAttempt = apps.get_model("mcqs", "MCQAttempt")
    MCQAttempt.objects.all().update(is_submitted=True)


class Migration(migrations.Migration):

    dependencies = [
        ('mcqs', '0003_cqattempt_is_submitted'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='coursemcq',
            name='is_submitted',
        ),
        migrations.AddField(
            model_name='mcqattempt',
            name='is_submitted',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_submissions, migrations.RunPython.noop),
    ]
