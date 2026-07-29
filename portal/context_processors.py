from .permissions import role_for
from .models import UserProfile

def portal_context(request):
    role = role_for(request.user) if request.user.is_authenticated else ""
    return {
        "portal_role": role,
        "can_edit_masters": role in {UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR},
        "is_portal_admin": role == UserProfile.Role.ADMIN,
        "is_operator": role == UserProfile.Role.OPERATOR,
        "is_agent": role == UserProfile.Role.AGENT,
        "is_client": role == UserProfile.Role.CLIENT,
    }
