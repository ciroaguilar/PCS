from django.contrib.auth import views as auth_views
from django.urls import include, path
from portal.views_auth import SecureLoginView, AuditedPasswordResetView, AuditedPasswordResetConfirmView

urlpatterns = [
    path("", include("portal.urls")),
    path("acceso/", SecureLoginView.as_view(), name="login"),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("clave/olvido/", AuditedPasswordResetView.as_view(template_name="registration/password_reset_form.html"), name="password_reset"),
    path("clave/olvido/enviado/", auth_views.PasswordResetDoneView.as_view(template_name="registration/password_reset_done.html"), name="password_reset_done"),
    path("clave/restablecer/<uidb64>/<token>/", AuditedPasswordResetConfirmView.as_view(template_name="registration/password_reset_confirm.html"), name="password_reset_confirm"),
    path("clave/restablecer/listo/", auth_views.PasswordResetCompleteView.as_view(template_name="registration/password_reset_complete.html"), name="password_reset_complete"),
]
