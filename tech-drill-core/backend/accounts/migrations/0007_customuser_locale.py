from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_encrypt_totp_secrets'),
    ]

    operations = [
        migrations.AddField(
            model_name='customuser',
            name='locale',
            field=models.CharField(default='ja', help_text='Preferred UI locale', max_length=10),
        ),
    ]
