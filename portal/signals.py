from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import AuditLog, UserProfile
from .services.audit import log_event

@receiver(post_save, sender=User)
def ensure_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance, defaults={"role": UserProfile.Role.ADMIN if instance.is_superuser else UserProfile.Role.AGENT})

@receiver(user_logged_in)
def audit_login(sender, request, user, **kwargs):
    log_event(request, AuditLog.Action.LOGIN, entity=user)

@receiver(user_logged_out)
def audit_logout(sender, request, user, **kwargs):
    if request:
        log_event(request, AuditLog.Action.LOGOUT, entity=user)

@receiver(user_login_failed)
def audit_login_failed(sender, credentials, request, **kwargs):
    if request:
        log_event(request, AuditLog.Action.LOGIN_FAILED, details={"username": credentials.get("username", "")}, success=False, status_code=401)
