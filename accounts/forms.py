from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import UserCreationForm

from . import security

from .models import User


class RegisterForm(UserCreationForm):

    email = forms.EmailField(label="Email", max_length=254)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "organization", "position")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот email уже зарегистрирован. Войдите или восстановите пароль.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.AUTHOR
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class RateLimitedAdminAuthenticationForm(AdminAuthenticationForm):
    def clean(self):
        if security.login_locked(self.request):
            raise forms.ValidationError(security.locked_message(), code="locked")
        try:
            cleaned_data = super().clean()
        except forms.ValidationError:
            security.login_failed(self.request)
            raise
        security.login_succeeded(self.request)
        return cleaned_data
