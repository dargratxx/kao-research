from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.utils.module_loading import import_string


@register(Tags.security)
def payment_provider_check(app_configs, **kwargs):
    try:
        provider = import_string(settings.PAYMENT_PROVIDER)
    except ImportError:
        return [Error("PAYMENT_PROVIDER указывает на несуществующий класс.", id="journal.E001")]
    if getattr(provider, "is_fake", False) and not settings.PAYMENT_ALLOW_FAKE:
        return [Error(
            "Подключена имитация оплаты (FakeProvider): любой платёж считается оплаченным.",
            hint="Подключите настоящую платёжную систему в PAYMENT_PROVIDER. "
                 "Имитация разрешена только при PAYMENT_ALLOW_FAKE=True (для разработки).",
            id="journal.E002",
        )]
    return []


@register(Tags.security, deploy=True)
def deploy_checks(app_configs, **kwargs):
    problems = []
    if settings.PAYMENT_ALLOW_FAKE:
        problems.append(Error(
            "PAYMENT_ALLOW_FAKE=True: на боевом сервере оплату можно будет обойти.",
            hint="Уберите PAYMENT_ALLOW_FAKE из .env на сервере.",
            id="journal.E003",
        ))
    if not settings.PROTECTED_MEDIA_ACCEL_PREFIX:
        problems.append(Warning(
            "Файлы статей отдаёт сам Django (PROTECTED_MEDIA_ACCEL_PREFIX не задан).",
            hint="На сервере настройте internal-локацию в nginx и DJANGO_PROTECTED_MEDIA_PREFIX (см. README). "
                 "Папку media нельзя открывать в nginx как обычную статику.",
            id="journal.W001",
        ))
    if settings.ADMIN_URL == "admin/":
        problems.append(Warning(
            "Админка открыта по стандартному адресу /admin/, его постоянно сканируют боты.",
            hint="Задайте другой адрес в DJANGO_ADMIN_URL.",
            id="journal.W002",
        ))
    return problems
