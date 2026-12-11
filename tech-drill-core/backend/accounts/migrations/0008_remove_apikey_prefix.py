from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0007_customuser_locale'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='apikey',
            name='prefix',
        ),
    ]
