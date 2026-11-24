from django.db import migrations


def sync_teacher_to_teachers(apps, schema_editor):
    Course = apps.get_model("courses", "Course")
    for course in Course.objects.filter(teacher__isnull=False):
        course.teachers.add(course.teacher)


class Migration(migrations.Migration):

    dependencies = [
        ('courses', '0003_delete_coursehighlight'),
    ]

    operations = [
        migrations.RunPython(sync_teacher_to_teachers, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='course',
            name='teacher',
        ),
    ]
