from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import RateLimitedAdminAuthenticationForm
from .models import User

admin.site.login_form = RateLimitedAdminAuthenticationForm


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Портал", {"fields": ("role", "organization", "position")}),
    )
    list_display = ("username", "email", "role", "is_staff")
    list_filter = UserAdmin.list_filter + ("role",)