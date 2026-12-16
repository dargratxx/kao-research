import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from accounts.models import User


class Issue(models.Model):
    title = models.CharField("Название выпуска", max_length=255)
    submissions_open = models.DateField("Приём заявок с")
    submissions_close = models.DateField("Приём заявок до")
    publication_date = models.DateField("Дата выхода", null=True, blank=True)

    def __str__(self):
        return self.title


def submission_file_path(instance, filename):
    return f"submissions/{timezone.now():%Y/%m}/{uuid.uuid4().hex}.docx"


class Submission(models.Model):
    MIN_PAGES = 8
    MAX_PAGES = 10

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        SECRETARY_CHECK = "secretary_check", "Проверка у секретаря"
        ANTIPLAGIARISM = "antiplagiarism", "Проверка на антиплагиат"
        REVIEWER_ASSIGNMENT = "reviewer_assignment", "Назначение рецензента"
        PEER_REVIEW = "peer_review", "На рецензии"
        REVISION = "revision", "На доработке у автора"
        REVISION_CHECK = "revision_check", "Проверка доработки"
        EDITING = "editing", "Редактирование"
        FINAL_CHECK = "final_check", "Проверка после корректировки"
        CHIEF_APPROVAL = "chief_approval", "На утверждении"
        AWAITING_PAYMENT = "awaiting_payment", "Ожидает оплаты"
        PAID = "paid", "Оплачено"
        PUBLISHED = "published", "Опубликована"
        REJECTED = "rejected", "Отклонена"

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    issue = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name="submissions")
    title = models.CharField("Название", max_length=500)
    abstract = models.TextField("Аннотация")
    keywords = models.CharField("Ключевые слова", max_length=500)
    udk = models.CharField("УДК", max_length=50, blank=True)
    direction = models.CharField("Научное направление", max_length=255, blank=True)
    languages = models.CharField("Языки статьи", max_length=50, help_text="Например: ru,en")
    pages = models.PositiveIntegerField("Число страниц", null=True, blank=True)
    pages_declared = models.PositiveIntegerField("Страниц в свойствах файла", null=True, blank=True)
    pages_rendered = models.PositiveIntegerField("Страниц по вёрстке файла", null=True, blank=True)
    pages_estimated = models.PositiveIntegerField("Страниц по содержимому (оценка)", null=True, blank=True)
    pages_warning = models.TextField("Подозрение на подделку числа страниц", blank=True)
    security_log = models.TextField("Попытки обойти проверки файла", blank=True)
    file = models.FileField("Файл статьи", upload_to=submission_file_path)
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.DRAFT)
    originality = models.PositiveSmallIntegerField(
        "Оригинальность, %", null=True, blank=True, validators=[MaxValueValidator(100)]
    )
    price = models.DecimalField(
        "Сумма к оплате, сом",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
        limit_choices_to={"role": "reviewer"},
        verbose_name="Рецензент",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_editable(self):
        return self.status in (self.Status.DRAFT, self.Status.REVISION)

    @property
    def pages_problem(self):
        if self.pages is None:
            return "число страниц не определено, проверьте файл"
        if self.pages < self.MIN_PAGES:
            return f"меньше {self.MIN_PAGES}"
        if self.pages > self.MAX_PAGES:
            return f"больше {self.MAX_PAGES}"
        return ""

    def apply_page_check(self, check):
        self.pages = check.pages
        self.pages_declared = check.declared
        self.pages_rendered = check.rendered
        self.pages_estimated = check.estimated_display
        self.pages_warning = check.warning

    def log_security_event(self, text):
        line = f"{timezone.localtime():%d.%m.%Y %H:%M} — {text}"
        self.security_log = f"{self.security_log}\n{line}".strip()
        if self.pk:
            Submission.objects.filter(pk=self.pk).update(security_log=self.security_log)

    def languages_display(self):
        names = {"ky": "Кыргызский", "ru": "Русский", "en": "Английский"}
        return ", ".join(names.get(code, code) for code in self.languages.split(",") if code)

    def __str__(self):
        return self.title


class Comment(models.Model):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, verbose_name="Кто написал")
    role = models.CharField("Роль", max_length=20)
    text = models.TextField("Текст")
    created_at = models.DateTimeField("Дата", auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Комментарий"
        verbose_name_plural = "Комментарии"

    @property
    def role_display(self):
        return User.Role(self.role).label if self.role in User.Role.values else self.role

    @property
    def is_scientific(self):
        return self.role == User.Role.REVIEWER

    def __str__(self):
        return f"{self.role_display}: {self.text[:50]}"


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает оплаты"
        PAID = "paid", "Оплачен"

    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name="payments", verbose_name="Заявка")
    amount = models.DecimalField("Сумма, сом", max_digits=10, decimal_places=2)
    status = models.CharField("Статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField("Платёжная система", max_length=50)
    external_id = models.CharField("Номер у платёжной системы", max_length=100, blank=True)
    qr_text = models.TextField("Данные для QR", blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    paid_at = models.DateTimeField("Оплачен", null=True, blank=True)

    class Meta:
        verbose_name = "Платёж"
        verbose_name_plural = "Платежи"

    def __str__(self):
        return f"Заказ № {self.pk}: {self.amount} сом"



@receiver(post_delete, sender=Submission)
def delete_submission_file(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
