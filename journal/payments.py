import logging
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from .models import Payment, Submission


@dataclass
class Invoice:
    external_id: str
    qr_text: str


logger = logging.getLogger("security")


class PaymentProvider:
    name = ""
    is_fake = False

    def start(self, payment):
        raise NotImplementedError

    def is_paid(self, payment):
        raise NotImplementedError


class FakeProvider(PaymentProvider):

    name = "fake"
    is_fake = True

    def start(self, payment):
        return Invoice(
            external_id=f"FAKE-{payment.pk}",
            qr_text=f"{settings.PAYMENT_RECIPIENT}; заказ № {payment.pk}; {payment.amount} сом",
        )

    def is_paid(self, payment):
        return True


def get_provider():
    provider = import_string(settings.PAYMENT_PROVIDER)()
    if provider.is_fake and not settings.PAYMENT_ALLOW_FAKE:
        raise ImproperlyConfigured(
            "Подключена имитация оплаты (FakeProvider), а PAYMENT_ALLOW_FAKE выключен. "
            "Подключите настоящую платёжную систему."
        )
    return provider


class PaymentNotAllowed(Exception):
    pass


def start_payment(submission):
    if submission.status != Submission.Status.AWAITING_PAYMENT or not submission.price:
        raise PaymentNotAllowed
    provider = get_provider()
    payment = submission.payments.filter(
        status=Payment.Status.PENDING, amount=submission.price, provider=provider.name
    ).first()
    if payment is None:
        payment = Payment.objects.create(
            submission=submission, amount=submission.price, provider=provider.name
        )
        invoice = provider.start(payment)
        payment.external_id = invoice.external_id
        payment.qr_text = invoice.qr_text
        payment.save(update_fields=["external_id", "qr_text"])
    return payment


def confirm_payment(payment):
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        submission = Submission.objects.select_for_update().get(pk=payment.submission_id)
        if payment.status == Payment.Status.PAID:
            return True
        if submission.status != Submission.Status.AWAITING_PAYMENT:
            return False
        if submission.price is None or payment.amount != submission.price:
            logger.warning("Сумма платежа %s не совпадает с суммой заявки %s", payment.pk, submission.pk)
            return False
        if not get_provider().is_paid(payment):
            return False
        payment.status = Payment.Status.PAID
        payment.paid_at = timezone.now()
        payment.save(update_fields=["status", "paid_at"])
        submission.status = Submission.Status.PAID
        submission.save(update_fields=["status", "updated_at"])
        return True
