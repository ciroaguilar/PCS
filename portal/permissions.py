from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from .models import Customer, UserProfile


def role_for(user):
    if not getattr(user, "is_authenticated", False):
        return ""
    if user.is_superuser:
        return UserProfile.Role.ADMIN
    try:
        return user.profile.role
    except UserProfile.DoesNotExist:
        return UserProfile.Role.AGENT


def require_roles(*roles):
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if role_for(request.user) not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def can_edit(user):
    return role_for(user) in {UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR}


def customer_access_allowed(request, customer):
    role = role_for(request.user)
    if role in {UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR}:
        return True
    if not customer.is_active:
        return False
    if role == UserProfile.Role.CLIENT:
        return getattr(request.user.profile, "customer_id", None) == customer.pk
    if role == UserProfile.Role.AGENT:
        return request.session.get("agent_allowed_ruc") == customer.pk
    return False


def require_customer_access(request, ruc):
    customer = get_object_or_404(Customer.objects, pk=ruc, is_active=True)
    if not customer_access_allowed(request, customer):
        raise PermissionDenied
    return customer
