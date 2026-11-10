from django.db import migrations, models


def preserve_explanation_notes(apps, schema_editor):
    CourseMCQQuestion = apps.get_model("mcqs", "CourseMCQQuestion")
    db_alias = schema_editor.connection.alias
    questions = CourseMCQQuestion.objects.using(db_alias).exclude(explanation_note="")
    for question in questions.iterator():
        if question.explanation:
            question.explanation = f"{question.explanation}\n\n{question.explanation_note}"
        else:
            question.explanation = question.explanation_note
        question.save(using=db_alias, update_fields=["explanation"])


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0008_cqanswer_feedback_and_grading_state"),
    ]

    operations = [
        migrations.RunPython(preserve_explanation_notes, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="coursemcqquestion",
            name="explanation_note",
        ),
        migrations.AddField(
            model_name="coursemcqquestion",
            name="explanation_video",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="mcq_explanations/video/",
            ),
        ),
        migrations.AddField(
            model_name="coursemcqquestion",
            name="explanation_image_url",
            field=models.URLField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="coursemcqquestion",
            name="explanation_audio_url",
            field=models.URLField(blank=True, default=""),
        ),
    ]
