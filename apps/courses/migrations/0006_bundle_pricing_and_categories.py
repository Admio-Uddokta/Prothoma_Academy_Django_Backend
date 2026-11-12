from django.db import migrations, models
import django.db.models.deletion
from decimal import Decimal


def populate_bundle_metadata(apps, schema_editor):
    Bundle = apps.get_model("courses", "Bundle")
    alias = schema_editor.connection.alias
    for bundle in Bundle.objects.using(alias).all().iterator():
        courses = bundle.courses.using(alias).select_related("subcategory").all()
        regular_price = Decimal("0.00")
        first_course = None
        for course in courses.iterator():
            if first_course is None:
                first_course = course
            regular_price += course.discounted_price if course.discounted_price is not None else course.regular_price
        updates = {"regular_price": regular_price}
        if first_course:
            updates["subcategory_id"] = first_course.subcategory_id
            updates["category_id"] = first_course.subcategory.category_id
        Bundle.objects.using(alias).filter(pk=bundle.pk).update(**updates)


class Migration(migrations.Migration):
    dependencies = [
        ("courses", "0005_alter_course_teacher"),
    ]

    operations = [
        migrations.RenameField(
            model_name="bundle",
            old_name="price",
            new_name="discounted_price",
        ),
        migrations.RenameField(
            model_name="bundle",
            old_name="original_price",
            new_name="regular_price",
        ),
        migrations.AddField(
            model_name="bundle",
            name="cover_image_url",
            field=models.URLField(blank=True, default="", max_length=1000),
        ),
        migrations.AddField(
            model_name="bundle",
            name="category",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="bundles", to="courses.category"),
        ),
        migrations.AddField(
            model_name="bundle",
            name="subcategory",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="bundles", to="courses.subcategory"),
        ),
        migrations.RunPython(populate_bundle_metadata, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="bundle",
            name="regular_price",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.AlterField(
            model_name="bundle",
            name="discounted_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
    ]
