import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("courses", "0002_initial"),
        ("payments", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="paymentsubmission",
            name="course",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="payment_submissions",
                to="courses.course",
            ),
        ),
        migrations.AddField(
            model_name="paymentsubmission",
            name="bundle",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="payment_submissions",
                to="courses.bundle",
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentsubmission",
            constraint=models.CheckConstraint(
                condition=(models.Q(course__isnull=False, bundle__isnull=True) | models.Q(course__isnull=True, bundle__isnull=False)),
                name="payment_submission_one_target",
            ),
        ),
    ]
