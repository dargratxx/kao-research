"""Цикл заявки: кто на каком статусе работает и какие кнопки видит.

STEPS[статус] = (роль, которая работает с заявкой, {кнопка: Action})
Администратор (role=admin) и суперпользователь могут нажимать любые кнопки.
"""
from dataclasses import dataclass

from accounts.models import User

from .models import Submission

S = Submission.Status
R = User.Role


@dataclass
class Action:
    label: str
    to: str
    message: str
    main: bool = False
    needs_comment: bool = False
    fills_form: bool = False


STEPS = {
    S.SECRETARY_CHECK: (R.EXECUTIVE_SECRETARY, {
        "accept": Action("Требования выполнены", S.ANTIPLAGIARISM,
                         "Заявка передана на проверку антиплагиатом.", main=True),
        "revision": Action("Вернуть автору на исправление", S.REVISION,
                           "Заявка возвращена автору на исправление.", needs_comment=True),
        "reject": Action("Отклонить", S.REJECTED, "Заявка отклонена.", needs_comment=True),
    }),
    S.ANTIPLAGIARISM: (R.EXECUTIVE_SECRETARY, {
        "accept": Action("Сохранить и передать главному редактору", S.REVIEWER_ASSIGNMENT,
                         "Заявка передана главному редактору для назначения рецензента.",
                         main=True, fills_form=True),
    }),
    S.REVIEWER_ASSIGNMENT: (R.CHIEF_EDITOR, {
        "accept": Action("Назначить рецензента", S.PEER_REVIEW,
                         "Рецензент назначен.", main=True, fills_form=True),
    }),
    S.PEER_REVIEW: (R.REVIEWER, {
        "revision": Action("Отправить автору на доработку", S.REVISION,
                           "Заявка отправлена автору на доработку.", main=True, needs_comment=True),
        "accept": Action("Замечаний нет", S.EDITING,
                         "Заявка передана на редактирование."),
    }),
    S.REVISION_CHECK: (R.EXECUTIVE_SECRETARY, {
        "accept": Action("Доработка принята", S.EDITING,
                         "Заявка передана на редактирование.", main=True),
        "revision": Action("Вернуть на повторную доработку", S.REVISION,
                           "Заявка снова возвращена автору на доработку.", needs_comment=True),
    }),
    S.EDITING: (R.EDITOR, {
        "accept": Action("Редактирование завершено", S.FINAL_CHECK,
                         "Заявка передана секретарю на проверку.", main=True),
    }),
    S.FINAL_CHECK: (R.EXECUTIVE_SECRETARY, {
        "accept": Action("Передать главному редактору", S.CHIEF_APPROVAL,
                         "Заявка передана главному редактору на утверждение.", main=True),
        "back": Action("Вернуть редактору", S.EDITING,
                       "Заявка возвращена на редактирование."),
    }),
    S.CHIEF_APPROVAL: (R.CHIEF_EDITOR, {
        "accept": Action("Одобрить и выставить счёт", S.AWAITING_PAYMENT,
                         "Заявка одобрена и ожидает оплаты.", main=True, fills_form=True),
        "revision": Action("Вернуть автору на доработку", S.REVISION,
                           "Заявка возвращена автору на доработку.", needs_comment=True),
        "reject": Action("Отклонить", S.REJECTED, "Заявка отклонена.", needs_comment=True),
    }),
    S.PAID: (R.EXECUTIVE_SECRETARY, {
        "publish": Action("Опубликовать", S.PUBLISHED, "Статья опубликована.", main=True),
    }),
}


NEXT_HINTS = {
    S.SECRETARY_CHECK: "проверьте поля и требования к статье.",
    S.ANTIPLAGIARISM: "введите процент оригинальности.",
    S.REVIEWER_ASSIGNMENT: "назначьте рецензента.",
    S.PEER_REVIEW: "напишите рецензию.",
    S.REVISION_CHECK: "проверьте доработку автора.",
    S.EDITING: "отредактируйте статью.",
    S.FINAL_CHECK: "проверьте статью после корректировки.",
    S.CHIEF_APPROVAL: "утвердите статью.",
    S.PAID: "опубликуйте статью.",
}


def can_open_as_staff(user, submission):
    if not user.is_authenticated or not user.is_editorial:
        return False
    if submission.status == S.DRAFT or submission.author_id == user.id:
        return False
    if user.role == R.REVIEWER and not user.is_superuser:
        return submission.reviewer_id == user.id
    return True


def can_download(user, submission):
    if not user.is_authenticated:
        return False
    return submission.author_id == user.id or can_open_as_staff(user, submission)


def can_act(user, submission):
    """Может ли пользователь нажимать кнопки по этой заявке сейчас."""
    step = STEPS.get(submission.status)
    if step is None:
        return False
    if not can_open_as_staff(user, submission):
        return False
    if user.is_superuser or user.role == R.ADMIN:
        return True
    role = step[0]
    if user.role != role:
        return False
    if role == R.REVIEWER:
        return submission.reviewer_id == user.id
    return True


def queue_statuses(user):
    """Статусы заявок, которые ждут действия этого пользователя."""
    if user.is_superuser or user.role == R.ADMIN:
        return [s for s in S.values if s != S.DRAFT]
    return [status for status, (role, _) in STEPS.items() if role == user.role]


def status_after_author_sends(submission):
    """Куда уходит заявка, когда автор нажимает «Отправить»."""
    if submission.status == S.REVISION and submission.reviewer_id:
        return S.REVISION_CHECK
    return S.SECRETARY_CHECK
