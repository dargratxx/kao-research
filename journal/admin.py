from django.contrib import admin

from .models import Comment, Issue, Payment, Submission

admin.site.register(Issue)


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    inlines = [CommentInline]
    list_display = ("title", "author", "status", "reviewer", "issue", "created_at")
    list_filter = ("status", "issue")
    readonly_fields = ("pages_declared", "pages_rendered", "pages_estimated", "pages_warning", "security_log")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "submission", "amount", "status", "provider", "created_at", "paid_at")
    list_filter = ("status", "provider")

