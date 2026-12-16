from django.core.management.base import BaseCommand

from journal import docx
from journal.models import Submission


class Command(BaseCommand):
    help = "Заново проверяет файлы всех заявок: безопасность и число страниц (например, после обновления проверок)."

    def handle(self, *args, **options):
        checked = flagged = 0
        for submission in Submission.objects.exclude(file="").order_by("pk"):
            label = f"заявка {submission.pk} «{submission.title[:40]}»"
            try:
                with submission.file.open("rb") as handle:
                    check = docx.inspect(handle, Submission.MIN_PAGES, Submission.MAX_PAGES)
            except FileNotFoundError:
                self.stdout.write(self.style.WARNING(f"{label}: файл не найден"))
                continue
            except docx.NotDocx:
                self.stdout.write(self.style.WARNING(f"{label}: файл повреждён или это не DOCX"))
                continue
            except docx.UnsafeDocx as problem:
                submission.log_security_event(f"при перепроверке файл признан опасным: {problem}")
                self.stdout.write(self.style.ERROR(f"{label}: опасный файл — {problem}"))
                flagged += 1
                continue
            submission.apply_page_check(check)
            if check.warning:
                submission.log_security_event(f"при перепроверке: {check.warning}")
                flagged += 1
                self.stdout.write(self.style.ERROR(f"{label}: {check.warning}"))
            submission.save(update_fields=[
                "pages", "pages_declared", "pages_rendered", "pages_estimated", "pages_warning", "security_log",
            ])
            checked += 1
        self.stdout.write(self.style.SUCCESS(f"Проверено файлов: {checked}, с замечаниями: {flagged}"))
