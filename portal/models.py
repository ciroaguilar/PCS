import uuid
from pathlib import Path
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

RUC_VALIDATOR = RegexValidator(r"^[A-Za-z0-9]{11}$", "El RUC debe tener exactamente 11 caracteres alfanuméricos.")


def protected_upload_path(instance, filename):
    ext = Path(filename).suffix.lower()
    return f"protected/{instance.__class__.__name__.lower()}/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}"


class ActiveManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_active=True)


class SoftDeleteModel(models.Model):
    is_active = models.BooleanField(default=True, db_index=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    objects = models.Manager()
    active = ActiveManager()

    class Meta:
        abstract = True

    def deactivate(self):
        self.is_active = False
        self.deactivated_at = timezone.now()
        self.save(update_fields=["is_active", "deactivated_at"])


class Customer(SoftDeleteModel):
    ruc = models.CharField(max_length=11, primary_key=True, validators=[RUC_VALIDATOR])
    large_customer_code = models.CharField(max_length=30, blank=True, db_index=True)
    business_name = models.CharField(max_length=255, db_index=True)
    address = models.TextField(blank=True)
    segment = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    administrator_name = models.CharField(max_length=150, blank=True)
    administrator_email = models.EmailField(blank=True)
    administrator_phone = models.CharField(max_length=50, blank=True)
    billing_contact_name = models.CharField(max_length=150, blank=True)
    billing_contact_email = models.EmailField(blank=True)
    billing_contact_phone = models.CharField(max_length=50, blank=True)
    data_source = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["business_name", "ruc"]
        indexes = [models.Index(Lower("business_name"), name="cust_name_lower_idx")]

    def __str__(self):
        return f"{self.ruc} - {self.business_name}"


class UserProfile(models.Model):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrador"
        OPERATOR = "OPERATOR", "Operador"
        AGENT = "AGENT", "Agente de Atención"
        CLIENT = "CLIENT", "Cliente"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.AGENT, db_index=True)
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name="portal_users")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.role == self.Role.CLIENT and not self.customer_id:
            raise ValidationError({"customer": "El perfil Cliente debe estar vinculado a un RUC."})
        if self.role != self.Role.CLIENT:
            self.customer = None

    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"


class CloudOrder(SoftDeleteModel):
    class SourceMode(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        EXCEL = "EXCEL", "Excel"

    class Provider(models.TextChoices):
        AZURE = "AZURE", "Azure"
        AWS = "AWS", "AWS"
        GCP = "GCP", "GCP"
        HUAWEI = "HUAWEI CLOUD", "Huawei Cloud"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="cloud_orders")
    cloud_service = models.CharField(max_length=30, choices=Provider.choices)
    subscription_name = models.CharField(max_length=255, blank=True)
    domain_name = models.CharField(max_length=255, blank=True)
    wholesaler = models.CharField(max_length=100, blank=True)
    cloud_service_type = models.CharField(max_length=100, blank=True)
    customer_type = models.CharField(max_length=100, blank=True)
    order_type = models.CharField(max_length=150, blank=True)
    account_type = models.CharField(max_length=100, blank=True)
    per_code = models.CharField(max_length=60, blank=True)
    scheduled_end_date = models.DateField(null=True, blank=True)
    contracted_service = models.CharField(max_length=150, blank=True)
    payment_mode = models.CharField(max_length=150, blank=True)
    additional_payment_mode = models.CharField(max_length=150, blank=True)
    estimated_monthly_usd = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    billing_threshold_usd = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    came_from_other_provider = models.BooleanField(null=True, blank=True)
    came_from_credit_card = models.BooleanField(null=True, blank=True)
    existing_account_id = models.CharField(max_length=255, blank=True)
    enablement_type = models.CharField(max_length=180, blank=True)
    billing_name = models.CharField(max_length=150, blank=True)
    billing_email = models.EmailField(blank=True)
    billing_phone = models.CharField(max_length=50, blank=True)
    payg_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    payg_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri1y_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri1y_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri3y_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri3y_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    marketplace_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    marketplace_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    source_mode = models.CharField(max_length=10, choices=SourceMode.choices, default=SourceMode.MANUAL)
    source_file = models.FileField(upload_to=protected_upload_path, blank=True)
    source_original_name = models.CharField(max_length=255, blank=True)
    source_sha256 = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["customer", "cloud_service"]), models.Index(fields=["subscription_name"])]

    def __str__(self):
        return f"Pedido {self.pk} - {self.customer_id} - {self.cloud_service}"


class CloudService(SoftDeleteModel):
    PROVIDER_PRODUCT_MAP = {
        "HUAWEI CLOUD": ("537045", "1623"),
        "AWS": ("374579", "7167"),
        "AZURE": ("373752", "7164"),
        "GCP": ("537049", "1623"),
    }

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="cloud_services")
    order = models.ForeignKey(CloudOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="generated_services")
    cloud_provider = models.CharField(max_length=30, choices=CloudOrder.Provider.choices)
    wholesaler = models.CharField(max_length=100, blank=True)
    cloud_service_type = models.CharField(max_length=100, blank=True)
    product_code = models.CharField(max_length=20, db_index=True)
    concept_code = models.CharField(max_length=20)
    subscription_name = models.CharField(max_length=255)
    service_description = models.CharField(max_length=255, blank=True)
    project_number = models.CharField(max_length=80, blank=True)
    per_code = models.CharField(max_length=80, blank=True)
    activation_date = models.DateField(null=True, blank=True)
    operation_start_date = models.DateField(null=True, blank=True)
    term_months = models.PositiveIntegerField(null=True, blank=True)
    operation_end_date = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    last_mmr_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    last_mmr_date = models.DateField(null=True, blank=True)
    payg_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    payg_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri1y_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri1y_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri3y_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    ri3y_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    marketplace_cost_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    marketplace_price_pvp = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    contact_phone = models.CharField(max_length=50, blank=True)
    registration = models.CharField(max_length=100, blank=True)
    project_jp = models.CharField(max_length=120, blank=True)
    project_jp_phone = models.CharField(max_length=50, blank=True)
    project_jp_email = models.EmailField(blank=True)
    project_bm = models.CharField(max_length=120, blank=True)
    project_bm_phone = models.CharField(max_length=50, blank=True)
    project_bm_email = models.EmailField(blank=True)
    project_sm = models.CharField(max_length=120, blank=True)
    project_sm_phone = models.CharField(max_length=50, blank=True)
    project_sm_email = models.EmailField(blank=True)
    report_type = models.CharField(max_length=100, blank=True)
    observations = models.TextField(blank=True)
    record_status = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["customer__business_name", "product_code", "subscription_name"]
        constraints = [
            models.UniqueConstraint(
                "customer", "product_code", Lower("subscription_name"),
                name="uq_service_ruc_product_sub_ci",
            )
        ]
        indexes = [models.Index(Lower("subscription_name"), name="service_sub_lower_idx")]

    def clean(self):
        expected = self.PROVIDER_PRODUCT_MAP.get(self.cloud_provider)
        if expected and (self.product_code, self.concept_code) != expected:
            raise ValidationError("El producto y concepto no corresponden al proveedor seleccionado.")
        if not self.customer_id:
            return
        duplicate = CloudService.objects.filter(
            customer_id=self.customer_id,
            product_code=self.product_code,
            subscription_name__iexact=self.subscription_name,
        )
        if self.pk:
            duplicate = duplicate.exclude(pk=self.pk)
        if duplicate.exists():
            raise ValidationError("Ya existe un servicio con el mismo RUC, producto y suscripción.")

    def __str__(self):
        return f"{self.customer_id} - {self.product_code} - {self.subscription_name}"


class ConsumptionFile(models.Model):
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name="consumption_files")
    order = models.ForeignKey(CloudOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="consumption_files")
    billing_period = models.DateField(null=True, blank=True)
    file = models.FileField(upload_to=protected_upload_path)
    original_name = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveBigIntegerField()
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="consumption_uploads")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AuditLog(models.Model):
    class Action(models.TextChoices):
        SEARCH = "SEARCH", "Búsqueda"
        VIEW = "VIEW", "Consulta"
        CREATE = "CREATE", "Creación"
        UPDATE = "UPDATE", "Actualización"
        DEACTIVATE = "DEACTIVATE", "Baja"
        EXPORT = "EXPORT", "Exportación"
        DOWNLOAD = "DOWNLOAD", "Descarga"
        UPLOAD = "UPLOAD", "Carga de archivo"
        LOGIN = "LOGIN", "Inicio de sesión"
        LOGIN_FAILED = "LOGIN_FAILED", "Inicio fallido"
        LOGOUT = "LOGOUT", "Cierre de sesión"
        PASSWORD_RESET_REQUEST = "PASSWORD_RESET_REQUEST", "Solicitud de cambio de clave"
        PASSWORD_RESET_COMPLETE = "PASSWORD_RESET_COMPLETE", "Cambio de clave"
        ERROR = "ERROR", "Error"

    request_id = models.UUIDField(default=uuid.uuid4, editable=False, db_index=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    username_snapshot = models.CharField(max_length=150, blank=True)
    role_snapshot = models.CharField(max_length=30, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    action = models.CharField(max_length=40, choices=Action.choices, db_index=True)
    entity_type = models.CharField(max_length=80, blank=True, db_index=True)
    entity_id = models.CharField(max_length=120, blank=True)
    path = models.CharField(max_length=500, blank=True)
    http_method = models.CharField(max_length=10, blank=True)
    status_code = models.PositiveSmallIntegerField(default=200)
    success = models.BooleanField(default=True)
    details = models.JSONField(default=dict, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["created_at", "action"]), models.Index(fields=["username_snapshot", "created_at"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Los registros de auditoría son inmutables.")
        return super().save(*args, **kwargs)


class LoginThrottle(models.Model):
    key_hash = models.CharField(max_length=64, unique=True)
    failures = models.PositiveIntegerField(default=0)
    blocked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
