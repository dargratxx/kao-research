from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        AUTHOR = "author", "Автор"
        EXECUTIVE_SECRETARY = "executive_secretary", "Ответственный секретарь"
        CHIEF_EDITOR = "chief_editor", "Главный редактор"
        REVIEWER = "reviewer", "Рецензент"
        EDITOR = "editor", "Редактор"
        ADMIN = "admin", "Администратор"

    EDITORIAL_ROLES = (
        Role.EXECUTIVE_SECRETARY,
        Role.CHIEF_EDITOR,
        Role.REVIEWER,
        Role.EDITOR,
        Role.ADMIN,
    )

    role = models.CharField("Роль", max_length=20, choices=Role.choices, default=Role.AUTHOR)
    organization = models.CharField("Организация", max_length=255, blank=True)
    position = models.CharField("Должность или степень", max_length=255, blank=True)

    @property
    def is_editorial(self):
        return self.role in self.EDITORIAL_ROLES or self.is_superuser
