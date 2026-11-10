from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0004_remove_coursemcq_content_cou_lesson__d811b6_idx_and_more"),
    ]

    operations = [
        migrations.RenameField(
            model_name="coursecqquestion",
            old_name="image",
            new_name="question_image",
        ),
    ]
