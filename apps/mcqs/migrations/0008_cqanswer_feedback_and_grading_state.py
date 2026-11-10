from django.db import migrations, models


def mark_existing_graded_answers(apps, schema_editor):
    CQQuestionAnswer = apps.get_model("mcqs", "CQQuestionAnswer")
    db_alias = schema_editor.connection.alias
    CQQuestionAnswer.objects.using(db_alias).filter(
        attempt__status="graded"
    ).update(is_graded=True)


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0007_coursecqquestion_answer_attachment_url"),
    ]

    operations = [
        migrations.AddField(
            model_name="cqquestionanswer",
            name="feedback",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="cqquestionanswer",
            name="is_graded",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_graded_answers, migrations.RunPython.noop),
    ]
