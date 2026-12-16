import logging
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from accounts import security
from accounts.decorators import role_required
from accounts.models import User

from . import workflow
from . import payments
from .forms import CommentForm, OriginalityForm, PriceForm, ReviewerForm, SubmissionForm
from .models import Comment, Payment, Submission

logger = logging.getLogger("security")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
UPLOAD_LIMIT_MESSAGE = "Слишком много загрузок файла за последний час. Попробуйте позже."


@login_required
def submit(request, pk=None):
    submission = None
    if pk:
        submission = get_object_or_404(Submission, pk=pk, author=request.user)
        if not submission.is_editable:
            messages.error(request, "Эту заявку уже нельзя изменить.")
            return redirect("cabinet")
    old_file = submission.file.name if submission else ""

    if request.method == "POST":
        sending = request.POST.get("action") == "send"
        if request.FILES.get("file"):
            user_key = str(request.user.pk)
            if security.is_limited("upload-user", user_key, settings.UPLOAD_MAX_PER_HOUR):
                logger.warning("Слишком много загрузок файлов от пользователя %s", request.user.pk)
                form = SubmissionForm(request.POST, instance=submission, sending=sending)
                messages.error(request, UPLOAD_LIMIT_MESSAGE)
                return render(request, "journal/submit.html", {"form": form}, status=429)
            security.hit("upload-user", user_key, 60 * 60)
        form = SubmissionForm(request.POST, request.FILES, instance=submission, sending=sending)
        valid = form.is_valid()
        if submission is not None and not valid:
            _log_rejected_upload(submission, form)
        if valid:
            submission = form.save(commit=False)
            submission.author = request.user
            if form.page_check and form.page_check.warning:
                submission.log_security_event(f"загружен файл, {form.page_check.warning}")
            if sending:
                submission.status = workflow.status_after_author_sends(submission)
                messages.success(request, "Ваша работа отправлена в редакцию.")
            else:
                if submission.status == Submission.Status.REVISION:
                    messages.success(request, "Изменения сохранены. Не забудьте отправить заявку.")
                else:
                    submission.status = Submission.Status.DRAFT
                    messages.success(request, "Заявка сохранена в черновик.")
            submission.save()
            if old_file and old_file != submission.file.name:
                storage = submission.file.storage
                transaction.on_commit(lambda: storage.delete(old_file))
            return redirect("cabinet")
    else:
        form = SubmissionForm(instance=submission)
    return render(request, "journal/submit.html", {"form": form})


def _log_rejected_upload(submission, form):
    if form.page_check and form.page_check.warning:
        submission.log_security_event(f"файл не принят, {form.page_check.warning}")
    elif form.file_rejected:
        submission.log_security_event(f"файл не принят проверкой безопасности: {form.file_rejected}")


@login_required
def cabinet(request):
    submissions = Submission.objects.filter(author=request.user).order_by("-created_at")
    return render(request, "journal/cabinet.html", {"submissions": submissions})


@login_required
def submission_detail(request, pk):
    submission = get_object_or_404(Submission, pk=pk, author=request.user)
    return render(request, "journal/detail.html", {"s": submission})


PAGES_CHECKERS = (User.Role.EXECUTIVE_SECRETARY, User.Role.CHIEF_EDITOR, User.Role.ADMIN)


@role_required(*User.EDITORIAL_ROLES)
def editor_queue(request):
    submissions = Submission.objects.filter(status__in=workflow.queue_statuses(request.user))
    submissions = submissions.exclude(status=Submission.Status.DRAFT).exclude(author=request.user)
    if request.user.role == User.Role.REVIEWER and not request.user.is_superuser:
        submissions = submissions.filter(reviewer=request.user)
    submissions = submissions.select_related("author", "issue").order_by("created_at")
    return render(request, "journal/editor_queue.html", {
        "submissions": submissions,
        "show_pages_problem": _checks_pages(request.user),
    })


def _checks_pages(user):
    return user.is_superuser or user.role in PAGES_CHECKERS


@role_required(*User.EDITORIAL_ROLES)
def editor_review(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    user = request.user

    if not workflow.can_open_as_staff(user, submission):
        raise Http404
    status_on_open = submission.status

    can_act = workflow.can_act(user, submission)
    actions = workflow.STEPS[submission.status][1] if can_act else {}

    form_class = {
        Submission.Status.ANTIPLAGIARISM: OriginalityForm,
        Submission.Status.REVIEWER_ASSIGNMENT: ReviewerForm,
        Submission.Status.CHIEF_APPROVAL: PriceForm,
    }.get(submission.status) if can_act else None
    form = form_class(instance=submission) if form_class else None

    scientific = submission.status == Submission.Status.PEER_REVIEW
    wants_comment = any(a.needs_comment for a in actions.values())
    comment_form = CommentForm(scientific=scientific) if wants_comment else None

    if request.method == "POST" and can_act:
        action = actions.get(request.POST.get("action"))
        if action:
            filled_form = None
            if form_class and action.fills_form:
                form = filled_form = form_class(request.POST, instance=submission)
            if wants_comment:
                comment_form = CommentForm(request.POST, scientific=scientific, required=action.needs_comment)
            forms_ok = [f.is_valid() for f in (filled_form, comment_form) if f is not None]
            if all(forms_ok):
                with transaction.atomic():
                    still_same = Submission.objects.select_for_update().filter(
                        pk=submission.pk, status=status_on_open
                    ).exists()
                    if not still_same:
                        messages.error(request, "Заявку уже изменил другой сотрудник. Проверьте её текущий статус.")
                        return redirect("editor_review", pk=submission.pk)
                    if filled_form is not None:
                        submission = filled_form.save(commit=False)
                    submission.status = action.to
                    submission.save()
                    if comment_form and comment_form.cleaned_data["text"].strip():
                        Comment.objects.create(
                            submission=submission,
                            author=user,
                            role=user.role if user.role in User.EDITORIAL_ROLES else User.Role.ADMIN,
                            text=comment_form.cleaned_data["text"].strip(),
                        )
                if workflow.can_act(user, submission):
                    hint = workflow.NEXT_HINTS.get(submission.status, "")
                    messages.success(request, f"{action.message} Дальше: {hint}")
                    return redirect("editor_review", pk=submission.pk)
                messages.success(request, action.message)
                return redirect("editor_queue")

    return render(request, "journal/editor_review.html", {
        "s": submission,
        "actions": actions,
        "form": form,
        "comment_form": comment_form,
        "show_pages_problem": _checks_pages(user),
    })


@require_GET
@login_required
def submission_file(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    if not submission.file or not workflow.can_download(request.user, submission):
        logger.warning("Отказ в доступе к файлу заявки %s пользователю %s", pk, request.user.pk)
        raise Http404
    filename = f"article-{submission.pk}.docx"
    accel_prefix = settings.PROTECTED_MEDIA_ACCEL_PREFIX
    if accel_prefix:
        response = HttpResponse(content_type=DOCX_MIME)
        response["X-Accel-Redirect"] = accel_prefix.rstrip("/") + "/" + quote(submission.file.name)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
    else:
        try:
            handle = submission.file.open("rb")
        except FileNotFoundError:
            raise Http404
        response = FileResponse(handle, as_attachment=True, filename=filename, content_type=DOCX_MIME)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return response


@login_required
def submission_pay(request, pk):
    submission = get_object_or_404(Submission, pk=pk, author=request.user)
    if submission.status == Submission.Status.PAID:
        payment = submission.payments.filter(status=Payment.Status.PAID).last()
        return render(request, "journal/payment_done.html", {"s": submission, "payment": payment})
    try:
        payment = payments.start_payment(submission)
    except payments.PaymentNotAllowed:
        messages.error(request, "Эту заявку сейчас нельзя оплатить.")
        return redirect("submission_detail", pk=submission.pk)

    if request.method == "POST":
        if payments.confirm_payment(payment):
            return redirect("submission_pay", pk=submission.pk)
        messages.error(request, "Оплата пока не поступила. Попробуйте проверить ещё раз через минуту.")
        return redirect("submission_pay", pk=submission.pk)

    return render(request, "journal/payment.html", {
        "s": submission,
        "payment": payment,
        "recipient": settings.PAYMENT_RECIPIENT,
        "fake_provider": payments.get_provider().is_fake,
    })

