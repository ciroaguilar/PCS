import hashlib
from datetime import timedelta
from django.contrib.auth.views import LoginView, PasswordResetView, PasswordResetConfirmView
from django.db import transaction
from django.urls import reverse_lazy
from django.utils import timezone
from .models import AuditLog, LoginThrottle
from .services.audit import client_ip, log_event

MAX_FAILURES = 5
BLOCK_MINUTES = 15


def throttle_keys(prefix, request, identifier):
    ip = client_ip(request) or "unknown"
    normalized = (identifier or "").strip().casefold()
    values = [f"{prefix}|ip|{ip}", f"{prefix}|ip-id|{ip}|{normalized}"]
    return [hashlib.sha256(value.encode("utf-8")).hexdigest() for value in values]


def any_blocked(keys):
    now = timezone.now()
    return LoginThrottle.objects.filter(key_hash__in=keys, blocked_until__gt=now).exists()


def register_failures(keys):
    with transaction.atomic():
        for key in keys:
            record, _ = LoginThrottle.objects.select_for_update().get_or_create(key_hash=key)
            if record.blocked_until and record.blocked_until <= timezone.now():
                record.failures = 0
                record.blocked_until = None
            record.failures += 1
            if record.failures >= MAX_FAILURES:
                record.blocked_until = timezone.now() + timedelta(minutes=BLOCK_MINUTES)
            record.save()


class SecureLoginView(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        username = request.POST.get("username", "")
        self._throttle_keys = throttle_keys("login", request, username)
        if any_blocked(self._throttle_keys):
            form = self.get_form()
            form.add_error(None, "No fue posible iniciar sesión. Intente nuevamente más tarde.")
            log_event(request, AuditLog.Action.LOGIN_FAILED, details={"username": username, "reason": "rate_limited"}, success=False, status_code=429)
            self._skip_throttle_increment = True
            response = self.form_invalid(form)
            response.status_code = 429
            return response
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        keys = getattr(self, "_throttle_keys", None)
        if keys and not getattr(self, "_skip_throttle_increment", False):
            register_failures(keys)
        return super().form_invalid(form)

    def form_valid(self, form):
        keys = getattr(self, "_throttle_keys", None)
        if keys:
            LoginThrottle.objects.filter(key_hash__in=keys).delete()
        return super().form_valid(form)


class AuditedPasswordResetView(PasswordResetView):
    success_url = reverse_lazy("password_reset_done")

    def post(self, request, *args, **kwargs):
        email = request.POST.get("email", "")
        keys = throttle_keys("reset", request, email)
        if any_blocked(keys):
            log_event(request, AuditLog.Action.PASSWORD_RESET_REQUEST, details={"reason": "rate_limited"}, success=False, status_code=429)
            response = self.render_to_response(self.get_context_data(form=self.get_form()))
            response.status_code = 429
            return response
        register_failures(keys)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        log_event(self.request, AuditLog.Action.PASSWORD_RESET_REQUEST, details={"email": "[REDACTADO]"})
        return super().form_valid(form)


class AuditedPasswordResetConfirmView(PasswordResetConfirmView):
    success_url = reverse_lazy("password_reset_complete")
    def form_valid(self, form):
        response = super().form_valid(form)
        log_event(self.request, AuditLog.Action.PASSWORD_RESET_COMPLETE)
        return response
