from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0005_rename_cq_question_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="coursecqquestion",
            name="question_image_url",
            field=models.URLField(blank=True, default=""),
        ),
    ]
