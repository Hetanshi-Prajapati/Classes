import django.db.models.deletion
from django.db import migrations, models


def assign_existing_payment_years(apps, schema_editor):
    database = schema_editor.connection.alias
    FeePayment = apps.get_model("portal", "FeePayment")
    for payment in FeePayment.objects.using(database).select_related(
        "student__class_group"
    ).iterator():
        payment.academic_year_id = payment.student.class_group.academic_year_id
        payment.save(using=database, update_fields=["academic_year"])


class Migration(migrations.Migration):
    dependencies = [
        ("portal", "0008_user_mobile_number"),
    ]

    operations = [
        migrations.AddField(
            model_name="feepayment",
            name="academic_year",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="fee_payments",
                to="portal.academicyear",
            ),
        ),
        migrations.AlterField(
            model_name="feepayment",
            name="receipt_number",
            field=models.CharField(max_length=40),
        ),
        migrations.RunPython(
            assign_existing_payment_years,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="feepayment",
            name="academic_year",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="fee_payments",
                to="portal.academicyear",
            ),
        ),
        migrations.AddConstraint(
            model_name="feepayment",
            constraint=models.UniqueConstraint(
                fields=("academic_year", "receipt_number"),
                name="unique_receipt_per_academic_year",
            ),
        ),
        migrations.DeleteModel(
            name="FeeReceiptCounter",
        ),
    ]
