from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .forms import SubmissionForm
from .models import Submission

from accounts.decorators import role_required
from accounts.models import User


@login_required
def submit(request, pk=None):
    submission = None
    if pk:
        submission = get_object_or_404(Submission, pk=pk, author=request.user)
        if not submission.is_editable:
            messages.error(request, "Эту заявку уже нельзя изменить.")
            return redirect("cabinet")

    if request.method == "POST":
        form = SubmissionForm(request.POST, request.FILES, instance=submission)
        if form.is_valid():
            submission = form.save(commit=False)
            submission.author = request.user
            if request.POST.get("action") == "send":
                submission.status = Submission.Status.EDITOR_REVIEW
                messages.success(request, "Ваша работа отправлена на проверку.")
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

EDITOR_ROLES = (User.Role.EDITOR, User.Role.CHIEF_EDITOR, User.Role.ADMIN)


@role_required(*EDITOR_ROLES)
def editor_queue(request):
    submissions = (
        Submission.objects.filter(status=Submission.Status.EDITOR_REVIEW)
        .select_related("author", "issue")
        .order_by("created_at")
    )
    return render(request, "journal/editor_queue.html", {"submissions": submissions})
@role_required(*EDITOR_ROLES)
def editor_review(request, pk):
    submission = get_object_or_404(Submission, pk=pk)

    if request.method == "POST" and submission.status == Submission.Status.EDITOR_REVIEW:
        decisions = {
            "revision": (Submission.Status.REVISION, "Заявка возвращена автору на доработку."),
            "accept": (Submission.Status.PEER_REVIEW, "Заявка принята и передана на рецензию."),
            "reject": (Submission.Status.REJECTED, "Заявка отклонена."),
        }
        decision = decisions.get(request.POST.get("action"))
        if decision:
            submission.status, text = decision
            submission.save()
            messages.success(request, text)
            return redirect("editor_queue")

    return render(request, "journal/editor_review.html", {"s": submission})