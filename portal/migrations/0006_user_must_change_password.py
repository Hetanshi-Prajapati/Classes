from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("portal", "0005_restrict_owner_staff"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="must_change_password",
            field=models.BooleanField(default=False),
        ),
    ]
