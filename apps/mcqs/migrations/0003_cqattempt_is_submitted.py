from django.db import migrations, models


def mark_existing_submissions(apps, schema_editor):
    CQAttempt = apps.get_model("mcqs", "CQAttempt")
    submitted_ids = CQAttempt.objects.filter(answers__isnull=False).values_list("id", flat=True).distinct()
    CQAttempt.objects.filter(id__in=submitted_ids).update(is_submitted=True)


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0002_mcqattempt_answers"),
    ]

    operations = [
        migrations.AddField(
            model_name="cqattempt",
            name="is_submitted",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_submissions, migrations.RunPython.noop),
    ]
