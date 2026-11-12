from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("courses", "0006_bundle_pricing_and_categories"),
    ]

    operations = [
        migrations.AlterField(
            model_name="bundle",
            name="discounted_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
    ]
