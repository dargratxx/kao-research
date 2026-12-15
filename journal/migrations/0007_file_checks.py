import journal.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("journal", "0006_payment"),
    ]

    operations = [
        migrations.AddField(
            model_name="submission",
            name="pages_declared",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="Страниц в свойствах файла"
            ),
        ),
        migrations.AddField(
            model_name="submission",
            name="pages_estimated",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="Страниц по содержимому (оценка)"
            ),
        ),
        migrations.AddField(
            model_name="submission",
            name="pages_rendered",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="Страниц по вёрстке файла"
            ),
        ),
        migrations.AddField(
            model_name="submission",
            name="pages_warning",
            field=models.TextField(
                blank=True, verbose_name="Подозрение на подделку числа страниц"
            ),
        ),
        migrations.AddField(
            model_name="submission",
            name="security_log",
            field=models.TextField(
                blank=True, verbose_name="Попытки обойти проверки файла"
            ),
        ),
        migrations.AlterField(
            model_name="submission",
            name="file",
            field=models.FileField(
                upload_to=journal.models.submission_file_path,
                verbose_name="Файл статьи",
            ),
        ),
    ]
