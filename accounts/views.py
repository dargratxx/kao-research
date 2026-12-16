import logging

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.urls import reverse

from . import security
from .forms import RegisterForm

logger = logging.getLogger("security")

REGISTER_LIMIT_MESSAGE = "С вашего адреса уже зарегистрировано слишком много аккаунтов. Попробуйте позже."


def register(request):
    ip = security.client_ip(request)
    limited = security.is_limited("register-ip", ip, settings.REGISTRATION_MAX_PER_IP)
    if request.method == "POST" and not limited:
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            security.hit("register-ip", ip, settings.REGISTRATION_WINDOW_SECONDS)
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("home")
    else:
        form = RegisterForm()
    if limited and request.method == "POST":
        logger.warning("Ограничение регистрации для адреса %s", ip)
    return render(request, "accounts/register.html", {
        "form": form,
        "limit_message": REGISTER_LIMIT_MESSAGE if limited else "",
    }, status=429 if limited and request.method == "POST" else 200)


class RoleLoginView(LoginView):
    template_name = "accounts/login.html"

    def post(self, request, *args, **kwargs):
        if security.login_locked(request):
            context = self.get_context_data(form=self.get_form_class()(request))
            context["lockout_message"] = security.locked_message()
            return self.render_to_response(context, status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        security.login_failed(self.request)
        return super().form_invalid(form)

    def form_valid(self, form):
        security.login_succeeded(self.request)
        return super().form_valid(form)

    def get_success_url(self):
        url = self.get_redirect_url()
        if url:
            return url
        user = self.request.user
        if user.is_staff:
            return reverse("admin:index")
        if user.is_editorial:
            return reverse("editor_queue")
        return reverse("cabinet")
