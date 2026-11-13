from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .forms import SubmissionForm
from .models import Submission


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