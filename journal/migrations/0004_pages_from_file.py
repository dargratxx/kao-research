from django.db import migrations

from journal.docx import NotDocx, count_pages


def pages_from_file(apps, schema_editor):
    Submission = apps.get_model("journal", "Submission")
    for submission in Submission.objects.exclude(file=""):
        try:
            with submission.file.open("rb") as f:
                submission.pages = count_pages(f)
        except (FileNotFoundError, NotDocx):
            submission.pages = None
        submission.save(update_fields=["pages"])


class Migration(migrations.Migration):

    dependencies = [
        ("journal", "0003_remove_references_count"),
    ]

    operations = [
        migrations.RunPython(pages_from_file, migrations.RunPython.noop),
    ]
