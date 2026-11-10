from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0006_coursecqquestion_question_image_url"),
    ]

    operations = [
        migrations.AddField(
            model_name="coursecqquestion",
            name="answer_attachment_url",
            field=models.URLField(blank=True, default=""),
        ),
    ]
