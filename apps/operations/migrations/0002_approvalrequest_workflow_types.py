from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="approvalrequest",
            name="request_type",
            field=models.CharField(
                choices=[
                    ("module", "Module"), ("lesson", "Lesson"), ("mcq", "MCQ"),
                    ("cq", "CQ"), ("video", "Video"), ("course", "Course"),
                    ("profile", "Profile"), ("bundle", "Bundle"),
                    ("manual_enrollment", "Manual Enrollment"),
                    ("teacher_signup", "Teacher Signup"),
                ], db_index=True, default="lesson",
                help_text="The functional type of the item requiring approval", max_length=30,
            ),
        ),
    ]
