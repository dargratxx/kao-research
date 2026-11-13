from django.contrib import admin

from .models import Issue, Submission

admin.site.register(Issue)


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "status", "issue", "created_at")
    list_filter = ("status", "issue")