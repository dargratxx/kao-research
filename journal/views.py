from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import role_required
from accounts.models import User

from . import workflow
from . import payments
from .forms import CommentForm, OriginalityForm, PriceForm, ReviewerForm, SubmissionForm
from .models import Comment, Payment, Submission


@login_required
def submit(request, pk=None):
    submission = None
    if pk:
        submission = get_object_or_404(Submission, pk=pk, author=request.user)
        if not submission.is_editable:
            messages.error(request, "Эту заявку уже нельзя изменить.")
            return redirect("cabinet")

    if request.method == "POST":
        sending = request.POST.get("action") == "send"
        form = SubmissionForm(request.POST, request.FILES, instance=submission, sending=sending)
        if form.is_valid():
            submission = form.save(commit=False)
            submission.author = request.user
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
            return redirect("cabinet")
    else:
        form = SubmissionForm(instance=submission)
    return render(request, "journal/submit.html", {"form": form})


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
    if request.user.role == User.Role.REVIEWER:
        submissions = submissions.filter(reviewer=request.user)
    submissions = submissions.select_related("author", "issue").order_by("created_at")
    return render(request, "journal/editor_queue.html", {"submissions": submissions})


@role_required(*User.EDITORIAL_ROLES)
def editor_review(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    user = request.user

    if user.role == User.Role.REVIEWER and submission.reviewer_id != user.id:
        raise Http404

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
        "show_pages_problem": user.is_superuser or user.role in PAGES_CHECKERS,
    })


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
    })

