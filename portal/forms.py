from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from .models import CloudOrder, CloudService, ConsumptionFile, Customer, UserProfile
from .services.excel import validate_consumption_file, validate_xlsx

class DateInput(forms.DateInput):
    input_type = "date"

class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = [
            "ruc", "large_customer_code", "business_name", "address", "segment", "postal_code",
            "administrator_name", "administrator_email", "administrator_phone",
            "billing_contact_name", "billing_contact_email", "billing_contact_phone",
        ]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def clean_ruc(self):
        ruc = self.cleaned_data["ruc"].upper()
        if self.instance.pk and ruc != self.instance.pk:
            raise ValidationError("El RUC es la llave primaria y no puede modificarse.")
        return ruc

class CustomerRucMixin:
    def clean_customer_ruc(self):
        ruc = self.cleaned_data["customer_ruc"].upper()
        try:
            self.customer_obj = Customer.active.get(pk=ruc)
        except Customer.DoesNotExist as exc:
            raise ValidationError("No existe un cliente activo con ese RUC.") from exc
        return ruc

class CloudOrderForm(CustomerRucMixin, forms.ModelForm):
    customer_ruc = forms.CharField(max_length=11, label="Número de RUC", widget=forms.TextInput(attrs={"data-customer-ruc": "1", "autocomplete": "off"}))

    class Meta:
        model = CloudOrder
        exclude = ["customer", "source_mode", "source_file", "source_original_name", "source_sha256", "is_active", "deactivated_at"]
        widgets = {"scheduled_end_date": DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["customer_ruc"].initial = self.instance.customer_id

    def clean(self):
        cleaned = super().clean()
        customer = getattr(self, "customer_obj", None)
        if customer:
            self.instance.customer = customer
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.customer = self.customer_obj
        if not instance.pk:
            instance.source_mode = CloudOrder.SourceMode.MANUAL
        if commit:
            instance.save()
        return instance

class OrderImportForm(forms.Form):
    file = forms.FileField(label="Ficha de Alta Multicloud (.xlsx)")
    def clean_file(self):
        file = self.cleaned_data["file"]
        validate_xlsx(file)
        return file

class CloudServiceForm(CustomerRucMixin, forms.ModelForm):
    customer_ruc = forms.CharField(max_length=11, label="Número de RUC", widget=forms.TextInput(attrs={"data-customer-ruc": "1", "autocomplete": "off"}))

    class Meta:
        model = CloudService
        exclude = ["customer", "is_active", "deactivated_at"]
        widgets = {
            "activation_date": DateInput(), "operation_start_date": DateInput(),
            "operation_end_date": DateInput(), "last_mmr_date": DateInput(),
            "observations": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["order"].queryset = CloudOrder.active.select_related("customer")
        if self.instance and self.instance.pk:
            self.fields["customer_ruc"].initial = self.instance.customer_id

    def clean(self):
        cleaned = super().clean()
        order = cleaned.get("order")
        ruc = cleaned.get("customer_ruc")
        customer = getattr(self, "customer_obj", None)
        if customer:
            self.instance.customer = customer
        if order and ruc and order.customer_id != ruc:
            self.add_error("order", "El pedido seleccionado pertenece a otro RUC.")
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.customer = self.customer_obj
        if commit:
            instance.full_clean()
            instance.save()
        return instance

class ConsumptionUploadForm(forms.ModelForm):
    customer_ruc = forms.CharField(max_length=11, required=False, label="RUC relacionado")
    class Meta:
        model = ConsumptionFile
        fields = ["customer_ruc", "order", "billing_period", "file"]
        widgets = {"billing_period": DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["order"].queryset = CloudOrder.active.select_related("customer")

    def clean_file(self):
        file = self.cleaned_data["file"]
        validate_consumption_file(file)
        return file

    def clean_customer_ruc(self):
        ruc = self.cleaned_data.get("customer_ruc", "").strip().upper()
        if not ruc:
            self.customer_obj = None
            return ""
        try:
            self.customer_obj = Customer.active.get(pk=ruc)
        except Customer.DoesNotExist as exc:
            raise ValidationError("No existe un cliente activo con ese RUC.") from exc
        return ruc

    def clean(self):
        cleaned = super().clean()
        order = cleaned.get("order")
        customer = getattr(self, "customer_obj", None)
        if order and customer and order.customer_id != customer.pk:
            self.add_error("order", "El pedido seleccionado pertenece a otro RUC.")
        if order and not customer:
            self.customer_obj = order.customer
            cleaned["customer_ruc"] = order.customer_id
            customer = order.customer
        if not customer:
            self.add_error("customer_ruc", "Debe relacionar el archivo con un RUC o un pedido.")
        return cleaned

class PortalUserCreateForm(UserCreationForm):
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=UserProfile.Role.choices)
    customer = forms.ModelChoiceField(queryset=Customer.active.all(), required=False)
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "role", "customer", "password1", "password2")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("Ya existe un usuario con ese nombre.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Ya existe un usuario con ese correo.")
        return email

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == UserProfile.Role.CLIENT and not cleaned.get("customer"):
            self.add_error("customer", "El perfil Cliente debe asociarse a un RUC.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = self.cleaned_data["role"]
            profile.customer = self.cleaned_data.get("customer") if profile.role == UserProfile.Role.CLIENT else None
            profile.full_clean()
            profile.save()
        return user

class PortalUserUpdateForm(forms.ModelForm):
    role = forms.ChoiceField(choices=UserProfile.Role.choices)
    customer = forms.ModelChoiceField(queryset=Customer.active.all(), required=False)
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "is_active", "role", "customer")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            profile, _ = UserProfile.objects.get_or_create(user=self.instance)
            self.fields["role"].initial = profile.role
            self.fields["customer"].initial = profile.customer

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Ya existe un usuario con ese correo.")
        return email

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == UserProfile.Role.CLIENT and not cleaned.get("customer"):
            self.add_error("customer", "El perfil Cliente debe asociarse a un RUC.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = self.cleaned_data["role"]
            profile.customer = self.cleaned_data.get("customer") if profile.role == UserProfile.Role.CLIENT else None
            profile.full_clean()
            profile.save()
        return user
