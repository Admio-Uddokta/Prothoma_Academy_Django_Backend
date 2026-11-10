from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mcqs", "0009_update_mcq_explanation_media"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="coursecq",
            name="content_cou_lesson__72ded0_idx",
        ),
        migrations.RemoveIndex(
            model_name="coursecq",
            name="content_cou_module__a195d0_idx",
        ),
        migrations.RenameField(
            model_name="coursecq",
            old_name="is_active",
            new_name="is_published",
        ),
        migrations.AddIndex(
            model_name="coursecq",
            index=models.Index(
                fields=["lesson", "is_published"],
                name="content_cou_lesson__72ded0_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="coursecq",
            index=models.Index(
                fields=["module", "is_published"],
                name="content_cou_module__a195d0_idx",
            ),
        ),
    ]
