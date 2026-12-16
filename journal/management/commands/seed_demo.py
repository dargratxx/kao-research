from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from journal.models import Issue, Submission
from journal.samples import build_docx

PASSWORD = "Test12345!"  # nosec B105

USERS = [
    ("demo_author1", User.Role.AUTHOR, "Айгерим", "Тестова", "Кыргызский государственный университет (демо)"),
    ("demo_author2", User.Role.AUTHOR, "Бакыт", "Примеров", "Ошский государственный университет (демо)"),
    ("demo_secretary", User.Role.EXECUTIVE_SECRETARY, "Нуриза", "Секретарева", "Кыргызская академия образования (демо)"),
    ("demo_chief", User.Role.CHIEF_EDITOR, "Эркин", "Главредов", "Кыргызская академия образования (демо)"),
    ("demo_reviewer", User.Role.REVIEWER, "Гульмира", "Рецензентова", "Кыргызская академия образования (демо)"),
    ("demo_editor", User.Role.EDITOR, "Азамат", "Редакторов", "Кыргызская академия образования (демо)"),
    ("demo_admin", User.Role.ADMIN, "Админ", "Демо", "Кыргызская академия образования (демо)"),
]

ISSUE_TITLE = "Демо-выпуск журнала КАО"

SUBMISSIONS = [
    {
        "title": "Демо: цифровые инструменты в сельских школах",
        "author": "demo_author1",
        "status": Submission.Status.SECRETARY_CHECK,
        "direction": "Педагогика",
        "keywords": "цифровизация, сельская школа, учитель",
    },
    {
        "title": "Демо: билингвальное обучение в начальных классах",
        "author": "demo_author2",
        "status": Submission.Status.ANTIPLAGIARISM,
        "direction": "Лингвистика",
        "keywords": "билингвизм, начальная школа, кыргызский язык",
    },
    {
        "title": "Демо: оценивание проектной работы школьников",
        "author": "demo_author1",
        "status": Submission.Status.PEER_REVIEW,
        "direction": "Педагогика",
        "keywords": "проектное обучение, оценивание, критерии",
        "originality": 88,
        "reviewer": True,
    },
    {
        "title": "Демо: мотивация студентов педагогических вузов",
        "author": "demo_author2",
        "status": Submission.Status.REVISION,
        "direction": "Психология образования",
        "keywords": "мотивация, студенты, педагогический вуз",
        "originality": 91,
        "reviewer": True,
    },
    {
        "title": "Демо: история народного образования в Кыргызстане",
        "author": "demo_author1",
        "status": Submission.Status.AWAITING_PAYMENT,
        "direction": "История образования",
        "keywords": "история, народное образование, Кыргызстан",
        "originality": 94,
        "reviewer": True,
        "price": Decimal("3500.00"),
    },
]


class Command(BaseCommand):
    help = "Создаёт демо-пользователей, выпуск и заявки для разработки. Повторный запуск ничего не дублирует."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo только для разработки")

        with transaction.atomic():
            users = self.create_users()
            issue = self.create_issue()
            self.create_submissions(users, issue)

        self.stdout.write(self.style.SUCCESS(f"Готово. Пароль новых демо-пользователей: {PASSWORD}"))

    def report(self, created, label):
        if created:
            self.stdout.write(self.style.SUCCESS(f"Создано: {label}"))
        else:
            self.stdout.write(f"Уже было: {label}")

    def create_users(self):
        users = {}
        for username, role, first_name, last_name, organization in USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "role": role,
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": f"{username}@example.kg",
                    "organization": organization,
                    "is_staff": username == "demo_admin",
                    "is_superuser": username == "demo_admin",
                },
            )
            if created:
                user.set_password(PASSWORD)
                user.save(update_fields=["password"])
            users[username] = user
            self.report(created, f"пользователь {username} ({user.get_role_display()})")
        return users

    def create_issue(self):
        today = timezone.localdate()
        issue, created = Issue.objects.get_or_create(
            title=ISSUE_TITLE,
            defaults={
                "submissions_open": today - timedelta(days=7),
                "submissions_close": today + timedelta(days=60),
                "publication_date": today + timedelta(days=90),
            },
        )
        self.report(created, f"выпуск «{issue.title}», приём заявок {issue.submissions_open:%d.%m.%Y}–{issue.submissions_close:%d.%m.%Y}")
        return issue

    def create_submissions(self, users, issue):
        for number, data in enumerate(SUBMISSIONS, start=1):
            title = data["title"]
            submission, created = Submission.objects.get_or_create(
                title=title,
                defaults={
                    "author": users[data["author"]],
                    "issue": issue,
                    "abstract": f"Демонстрационная аннотация к статье «{title}».",
                    "keywords": data["keywords"],
                    "udk": "37.01",
                    "direction": data["direction"],
                    "languages": "ru",
                    "pages": 9,
                    "pages_declared": 9,
                    "pages_estimated": 9,
                    "file": ContentFile(build_docx(9, title=title, seed=number), name=f"demo-article-{number}.docx"),
                    "status": data["status"],
                    "originality": data.get("originality"),
                    "reviewer": users["demo_reviewer"] if data.get("reviewer") else None,
                    "price": data.get("price"),
                },
            )
            self.report(created, f"заявка «{title}» ({submission.get_status_display()})")
