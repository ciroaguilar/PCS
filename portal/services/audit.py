import json
from portal.models import AuditLog
from portal.permissions import role_for

SENSITIVE_KEYS = {"password", "password1", "password2", "token", "csrfmiddlewaretoken"}

def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or None


def clean_details(details):
    def scrub(value):
        if isinstance(value, dict):
            return {str(k): ("[REDACTADO]" if str(k).lower() in SENSITIVE_KEYS else scrub(v)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [scrub(v) for v in value]
        text = str(value) if value is not None else None
        return text[:1000] if isinstance(text, str) else text
    try:
        return json.loads(json.dumps(scrub(details or {}), ensure_ascii=False))
    except Exception:
        return {"note": "No fue posible serializar el detalle"}


def log_event(request, action, entity=None, entity_id="", details=None, success=True, status_code=200):
    try:
        user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
        AuditLog.objects.create(
            user=user,
            username_snapshot=user.get_username() if user else "",
            role_snapshot=role_for(user) if user else "",
            ip_address=client_ip(request),
            action=action,
            entity_type=(entity.__class__.__name__ if entity is not None else ""),
            entity_id=str(getattr(entity, "pk", entity_id) or ""),
            path=request.path[:500],
            http_method=request.method[:10],
            status_code=status_code,
            success=success,
            details=clean_details(details),
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
        )
    except Exception:
        pass
