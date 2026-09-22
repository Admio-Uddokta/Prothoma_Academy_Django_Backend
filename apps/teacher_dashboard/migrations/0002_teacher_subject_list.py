from django.db import migrations, models


def convert_subject_to_list(apps, schema_editor):
    TeacherProfile = apps.get_model("teacher_dashboard", "TeacherProfile")
    for profile in TeacherProfile.objects.exclude(teacher_subject="").iterator():
        profile.teacher_subjects = [profile.teacher_subject]
        profile.save(update_fields=["teacher_subjects"])


def convert_subject_to_string(apps, schema_editor):
    TeacherProfile = apps.get_model("teacher_dashboard", "TeacherProfile")
    for profile in TeacherProfile.objects.iterator():
        subjects = profile.teacher_subjects or []
        profile.teacher_subject = ", ".join(subjects)
        profile.save(update_fields=["teacher_subject"])


class Migration(migrations.Migration):

    dependencies = [
        ("teacher_dashboard", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="teacherprofile",
            name="teacher_subjects",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="A list of subjects taught by this teacher.",
            ),
        ),
        migrations.RunPython(convert_subject_to_list, convert_subject_to_string),
        migrations.RemoveField(
            model_name="teacherprofile",
            name="teacher_subject",
        ),
        migrations.RenameField(
            model_name="teacherprofile",
            old_name="teacher_subjects",
            new_name="teacher_subject",
        ),
    ]
