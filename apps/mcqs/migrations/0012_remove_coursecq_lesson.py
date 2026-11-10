from django.db import migrations, models


def move_cqs_to_lesson_module(apps, schema_editor):
    CourseCQ = apps.get_model("mcqs", "CourseCQ")
    database = schema_editor.connection.alias
    cqs = (
        CourseCQ.objects.using(database)
        .filter(module__isnull=True, lesson__isnull=False)
        .select_related("lesson")
    )
    for cq in cqs.iterator():
        cq.module_id = cq.lesson.module_id
        cq.save(using=database, update_fields=["module"])

    unassigned_ids = list(
        CourseCQ.objects.using(database)
        .filter(module__isnull=True)
        .values_list("id", flat=True)[:20]
    )
    if unassigned_ids:
        raise RuntimeError(
            "Cannot remove CourseCQ.lesson because these CQs have no module and no "
            f"lesson module to migrate: {unassigned_ids}. Assign each CQ to a module, "
            "then run migrations again."
        )


class Migration(migrations.Migration):

    dependencies = [
        ("lessons", "0001_initial"),
        ("mcqs", "0011_rename_content_cou_lesson__72ded0_idx_content_cou_lesson__12cc78_idx_and_more"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="coursecq",
            name="content_cou_lesson__12cc78_idx",
        ),
        migrations.RunPython(move_cqs_to_lesson_module, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="coursecq",
            name="lesson",
        ),
        migrations.AlterField(
            model_name="coursecq",
            name="module",
            field=models.ForeignKey(
                on_delete=models.CASCADE,
                related_name="cqs",
                to="lessons.module",
            ),
        ),
    ]
