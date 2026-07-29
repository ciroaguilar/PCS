from django.contrib import admin
from .models import AuditLog, CloudOrder, CloudService, ConsumptionFile, Customer, UserProfile

@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("ruc", "business_name", "large_customer_code", "segment", "is_active")
    search_fields = ("ruc", "business_name", "large_customer_code")
    readonly_fields = ("created_at", "updated_at", "deactivated_at")

@admin.register(CloudOrder)
class CloudOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "cloud_service", "subscription_name", "source_mode", "is_active")
    search_fields = ("customer__ruc", "customer__business_name", "subscription_name")

@admin.register(CloudService)
class CloudServiceAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "cloud_provider", "product_code", "subscription_name", "record_status", "is_active")
    search_fields = ("customer__ruc", "customer__business_name", "subscription_name", "product_code")

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "customer")

@admin.register(ConsumptionFile)
class ConsumptionFileAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "original_name", "uploaded_by", "created_at")
    readonly_fields = ("sha256", "size_bytes", "created_at")

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "username_snapshot", "role_snapshot", "ip_address", "action", "entity_type", "entity_id", "success")
    list_filter = ("action", "success", "role_snapshot")
    search_fields = ("username_snapshot", "entity_id", "path")
    readonly_fields = [field.name for field in AuditLog._meta.fields]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
