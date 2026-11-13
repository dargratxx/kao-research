from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        AUTHOR = "author", "Автор"
        EDITOR = "editor", "Редактор"
        REVIEWER = "reviewer", "Рецензент"
        CHIEF_EDITOR = "chief_editor", "Главный редактор"
        ADMIN = "admin", "Администратор"

    role = models.CharField("Роль", max_length=20, choices=Role.choices, default=Role.AUTHOR)
    organization = models.CharField("Организация", max_length=255, blank=True)
    position = models.CharField("Должность или степень", max_length=255, blank=True)