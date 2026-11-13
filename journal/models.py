from django.conf import settings
from django.db import models


class Issue(models.Model):
    title = models.CharField("Название выпуска", max_length=255)
    submissions_open = models.DateField("Приём заявок с")
    submissions_close = models.DateField("Приём заявок до")
    publication_date = models.DateField("Дата выхода", null=True, blank=True)

    def __str__(self):
        return self.title


class Submission(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        EDITOR_REVIEW = "editor_review", "На проверке у редактора"
        REVISION = "revision", "Нужны доработки"
        REJECTED = "rejected", "Отклонена"
        PEER_REVIEW = "peer_review", "На рецензии"
        AWAITING_PAYMENT = "awaiting_payment", "Ожидает оплаты"
        CHIEF_REVIEW = "chief_review", "На утверждении"
        PUBLISHED = "published", "Опубликована"

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    issue = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name="submissions")
    title = models.CharField("Название", max_length=500)
    abstract = models.TextField("Аннотация")
    keywords = models.CharField("Ключевые слова", max_length=500)
    udk = models.CharField("УДК", max_length=50, blank=True)
    direction = models.CharField("Научное направление", max_length=255, blank=True)
    languages = models.CharField("Языки статьи", max_length=50, help_text="Например: ru,en")
    file = models.FileField("Файл статьи", upload_to="submissions/%Y/%m/")
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_editable(self):
        return self.status in (self.Status.DRAFT, self.Status.REVISION)
    def languages_display(self):
        names = {"ky": "Кыргызский", "ru": "Русский", "en": "Английский"}
        return ", ".join(names.get(code, code) for code in self.languages.split(",") if code)   
    
    def __str__(self):
        return self.title