import re
from pathlib import Path
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import File
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import (
    CloudOrderForm, CloudServiceForm, ConsumptionUploadForm, CustomerForm,
    OrderImportForm, PortalUserCreateForm, PortalUserUpdateForm,
)
from .models import AuditLog, CloudOrder, CloudService, ConsumptionFile, Customer, UserProfile
from .permissions import can_edit, require_customer_access, require_roles, role_for, customer_access_allowed
from .services.audit import log_event
from .services.excel import excel_response, hash_uploaded_file, parse_order
from .services.orders import sync_service_from_order

MAX_SEARCH_RESULTS = 250


def _glob_regex(value):
    escaped = re.escape(value.strip())
    escaped = escaped.replace(r"\*", ".*").replace("%", ".*").replace(r"\?", ".")
    return f"^{escaped}$"


def _split_rucs(raw):
    values = [v.upper() for v in re.split(r"[\s,;]+", raw or "") if v]
    if len(values) > 100:
        raise ValidationError("Se permiten como máximo 100 RUC por búsqueda.")
    invalid = [v for v in values if not re.fullmatch(r"[A-Za-z0-9]{11}", v)]
    if invalid:
        raise ValidationError("Todos los RUC deben tener 11 caracteres alfanuméricos.")
    return values


def _customer_query(request, limit=True):
    role = role_for(request.user)
    searched = request.GET.get("buscar") == "1"
    qs = Customer.active.none()
    criteria = {}
    error = ""
    if role == UserProfile.Role.CLIENT:
        if searched and request.user.profile.customer_id:
            qs = Customer.active.filter(pk=request.user.profile.customer_id)
            criteria = {"ruc": request.user.profile.customer_id}
        return qs, searched, criteria, error
    if not searched:
        if role == UserProfile.Role.AGENT:
            request.session.pop("agent_allowed_ruc", None)
        return qs, False, criteria, error
    ruc_raw = request.GET.get("ruc", "").strip()
    name = request.GET.get("razon_social", "").strip()
    code = request.GET.get("codigo_gran_cliente", "").strip()
    criteria = {"ruc": ruc_raw, "razon_social": name, "codigo_gran_cliente": code}
    try:
        if role == UserProfile.Role.AGENT:
            if not re.fullmatch(r"[A-Za-z0-9]{11}", ruc_raw):
                raise ValidationError("El Agente debe ingresar un único RUC exacto de 11 caracteres.")
            qs = Customer.active.filter(pk=ruc_raw.upper())
            if qs.exists():
                request.session["agent_allowed_ruc"] = ruc_raw.upper()
            else:
                request.session.pop("agent_allowed_ruc", None)
        else:
            if not any([ruc_raw, name, code]):
                raise ValidationError("Ingrese al menos un criterio de búsqueda.")
            qs = Customer.active.all()
            if ruc_raw:
                qs = qs.filter(pk__in=_split_rucs(ruc_raw))
            if name:
                if len(name) > 120:
                    raise ValidationError("La Razón Social de búsqueda es demasiado extensa.")
                qs = qs.filter(business_name__iregex=_glob_regex(name) if any(c in name for c in "*?%") else re.escape(name))
            if code:
                qs = qs.filter(large_customer_code__iexact=code)
    except ValidationError as exc:
        error = "; ".join(exc.messages)
        qs = Customer.active.none()
    return (qs[:MAX_SEARCH_RESULTS] if limit else qs), True, criteria, error


@login_required
def dashboard(request):
    role = role_for(request.user)
    if role == UserProfile.Role.CLIENT and request.user.profile.customer_id:
        customer = request.user.profile.customer
        counts = {
            "customers": 1,
            "orders": customer.cloud_orders.filter(is_active=True).count(),
            "services": customer.cloud_services.filter(is_active=True).count(),
            "files": customer.consumption_files.count(),
        }
    elif role in {UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR}:
        counts = {
            "customers": Customer.active.count(),
            "orders": CloudOrder.active.count(),
            "services": CloudService.active.count(),
            "files": ConsumptionFile.objects.count(),
        }
    else:
        counts = {"customers": None, "orders": None, "services": None, "files": None}
    return render(request, "portal/dashboard.html", {"counts": counts})


@login_required
def customer_search(request):
    qs, searched, criteria, error = _customer_query(request)
    results = list(qs)
    if searched:
        log_event(request, AuditLog.Action.SEARCH, details={"entity": "Customer", "criteria": criteria, "result_count": len(results), "error": error}, success=not bool(error), status_code=400 if error else 200)
    return render(request, "portal/customer_search.html", {"results": results, "searched": searched, "search_error": error, "criteria": criteria})


@login_required
def customer_export(request):
    qs, searched, criteria, error = _customer_query(request, limit=False)
    if not searched or error:
        return HttpResponseBadRequest(error or "Debe ejecutar una búsqueda antes de exportar.")
    rows = [[
        c.ruc, c.large_customer_code, c.business_name, c.address, c.segment, c.postal_code,
        c.administrator_name, c.administrator_email, c.administrator_phone,
        c.billing_contact_name, c.billing_contact_email, c.billing_contact_phone,
    ] for c in qs]
    log_event(request, AuditLog.Action.EXPORT, details={"entity": "Customer", "criteria": criteria, "row_count": len(rows)})
    return excel_response("clientes.xlsx", [
        "Numero_RUC", "Codigo_Gran_Cliente", "Razon_Social", "Direccion", "Segmento", "Codigo_Postal",
        "Nombre_del_administrador", "e-mail_del_administrador", "Telefono_de_contacto_cliente",
        "Nombre_Contacto_Facturacion", "e-mail_Contacto_Facturacion", "Telefono_Contacto_Facturacion",
    ], rows, "Clientes")


@login_required
def customer_detail(request, ruc):
    customer = require_customer_access(request, ruc)
    orders = customer.cloud_orders.filter(is_active=True).order_by("-created_at")
    services = customer.cloud_services.filter(is_active=True).order_by("product_code", "subscription_name")
    files = customer.consumption_files.order_by("-created_at")
    log_event(request, AuditLog.Action.VIEW, entity=customer)
    return render(request, "portal/customer_detail.html", {"customer": customer, "orders": orders, "services": services, "consumption_files": files})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def customer_create(request):
    form = CustomerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        customer = form.save(commit=False)
        customer.data_source = "MANUAL"
        customer.save()
        log_event(request, AuditLog.Action.CREATE, entity=customer)
        messages.success(request, "Cliente creado correctamente.")
        return redirect("customer_detail", ruc=customer.pk)
    return render(request, "portal/entity_form.html", {"form": form, "title": "Crear cliente", "cancel_url": reverse("customer_search")})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def customer_update(request, ruc):
    customer = get_object_or_404(Customer.objects, pk=ruc, is_active=True)
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == "POST" and form.is_valid():
        customer = form.save()
        log_event(request, AuditLog.Action.UPDATE, entity=customer, details={"changed_fields": form.changed_data})
        messages.success(request, "Cliente actualizado correctamente.")
        return redirect("customer_detail", ruc=customer.pk)
    return render(request, "portal/entity_form.html", {"form": form, "title": "Editar cliente", "cancel_url": reverse("customer_detail", args=[ruc])})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def customer_deactivate(request, ruc):
    customer = get_object_or_404(Customer.objects, pk=ruc, is_active=True)
    if request.method == "POST":
        customer.deactivate()
        log_event(request, AuditLog.Action.DEACTIVATE, entity=customer)
        messages.success(request, "Cliente dado de baja de forma lógica.")
        return redirect("customer_search")
    return render(request, "portal/confirm_deactivate.html", {"object": customer, "title": "Dar de baja cliente", "cancel_url": reverse("customer_detail", args=[ruc])})


def _order_query(request, limit=True):
    role = role_for(request.user)
    searched = request.GET.get("buscar") == "1"
    qs = CloudOrder.active.none()
    criteria = {}
    error = ""
    if not searched:
        return qs, False, criteria, error
    ruc = request.GET.get("ruc", "").strip().upper()
    order_id = request.GET.get("pedido", "").strip()
    provider = request.GET.get("proveedor", "").strip().upper()
    subscription = request.GET.get("suscripcion", "").strip()
    criteria = {"ruc": ruc, "pedido": order_id, "proveedor": provider, "suscripcion": subscription}
    try:
        if role == UserProfile.Role.CLIENT:
            qs = CloudOrder.active.filter(customer=request.user.profile.customer, customer__is_active=True)
        elif role == UserProfile.Role.AGENT:
            if not re.fullmatch(r"[A-Za-z0-9]{11}", ruc):
                raise ValidationError("El Agente debe ingresar un RUC exacto.")
            if not Customer.active.filter(pk=ruc).exists():
                request.session.pop("agent_allowed_ruc", None)
                return CloudOrder.active.none(), True, criteria, error
            qs = CloudOrder.active.filter(customer_id=ruc, customer__is_active=True)
            request.session["agent_allowed_ruc"] = ruc
        else:
            if not any([ruc, order_id, provider, subscription]):
                raise ValidationError("Ingrese al menos un criterio de búsqueda.")
            qs = CloudOrder.active.all()
            if ruc:
                qs = qs.filter(customer_id__in=_split_rucs(ruc))
        if order_id:
            if not order_id.isdigit():
                raise ValidationError("El número de pedido debe ser numérico.")
            qs = qs.filter(pk=int(order_id))
        if provider:
            qs = qs.filter(cloud_service=provider)
        if subscription:
            qs = qs.filter(subscription_name__icontains=subscription)
    except ValidationError as exc:
        error = "; ".join(exc.messages)
        qs = CloudOrder.active.none()
    qs = qs.select_related("customer")
    return (qs[:MAX_SEARCH_RESULTS] if limit else qs), True, criteria, error


@login_required
def order_search(request):
    qs, searched, criteria, error = _order_query(request)
    results = list(qs)
    if searched:
        log_event(request, AuditLog.Action.SEARCH, details={"entity": "CloudOrder", "criteria": criteria, "result_count": len(results), "error": error}, success=not bool(error), status_code=400 if error else 200)
    return render(request, "portal/order_search.html", {"results": results, "searched": searched, "search_error": error, "criteria": criteria, "providers": CloudOrder.Provider.choices})


@login_required
def order_export(request):
    qs, searched, criteria, error = _order_query(request, limit=False)
    if not searched or error:
        return HttpResponseBadRequest(error or "Debe ejecutar una búsqueda antes de exportar.")
    rows = [[o.pk, o.customer_id, o.customer.business_name, o.cloud_service, o.subscription_name, o.order_type, o.wholesaler, o.estimated_monthly_usd, o.created_at] for o in qs]
    log_event(request, AuditLog.Action.EXPORT, details={"entity": "CloudOrder", "criteria": criteria, "row_count": len(rows)})
    return excel_response("pedidos_cloud.xlsx", ["Numero_Pedido", "Numero_RUC", "Razon_Social", "Servicio_Nube", "Suscripcion", "Tipo_Pedido", "Mayorista", "Recurrente_USD", "Fecha_Creacion"], rows, "Pedidos")


@login_required
def order_detail(request, pk):
    order = get_object_or_404(CloudOrder.objects.select_related("customer"), pk=pk, is_active=True)
    if not customer_access_allowed(request, order.customer):
        raise PermissionDenied
    log_event(request, AuditLog.Action.VIEW, entity=order)
    return render(request, "portal/order_detail.html", {"order": order, "services": order.generated_services.filter(is_active=True)})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def order_create(request):
    form = CloudOrderForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        order = form.save()
        service, service_created = sync_service_from_order(order)
        log_event(request, AuditLog.Action.CREATE, entity=order, details={"generated_service_id": service.pk})
        log_event(request, AuditLog.Action.CREATE if service_created else AuditLog.Action.UPDATE, entity=service, details={"source_order_id": order.pk, "automatic": True})
        messages.success(request, f"Pedido {order.pk} creado correctamente.")
        return redirect("order_detail", pk=order.pk)
    return render(request, "portal/entity_form.html", {"form": form, "title": "Crear pedido Cloud", "cancel_url": reverse("order_search"), "customer_lookup": True})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def order_import(request):
    form = OrderImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        upload = form.cleaned_data["file"]
        try:
            data = parse_order(upload)
            customer = Customer.active.get(pk=data.pop("customer_ruc"))
            digest = hash_uploaded_file(upload)
            with transaction.atomic():
                order = CloudOrder(customer=customer, source_mode=CloudOrder.SourceMode.EXCEL, source_original_name=Path(upload.name).name[:255], source_sha256=digest, **data)
                upload.seek(0)
                order.source_file.save(Path(upload.name).name, upload, save=False)
                order.full_clean()
                order.save()
                service, service_created = sync_service_from_order(order)
            log_event(request, AuditLog.Action.UPLOAD, entity=order, details={"filename": Path(upload.name).name, "sha256": digest, "generated_service_id": service.pk})
            log_event(request, AuditLog.Action.CREATE if service_created else AuditLog.Action.UPDATE, entity=service, details={"source_order_id": order.pk, "automatic": True})
            messages.success(request, f"Ficha importada como pedido {order.pk}.")
            return redirect("order_detail", pk=order.pk)
        except (ValidationError, Customer.DoesNotExist, IntegrityError) as exc:
            form.add_error("file", str(exc))
            log_event(request, AuditLog.Action.UPLOAD, details={"filename": Path(upload.name).name, "error": str(exc)}, success=False, status_code=400)
    return render(request, "portal/entity_form.html", {"form": form, "title": "Importar Ficha de Alta Multicloud", "cancel_url": reverse("order_search")})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def order_update(request, pk):
    order = get_object_or_404(CloudOrder.objects, pk=pk, is_active=True)
    form = CloudOrderForm(request.POST or None, instance=order)
    if request.method == "POST" and form.is_valid():
        order = form.save()
        service, service_created = sync_service_from_order(order)
        log_event(request, AuditLog.Action.UPDATE, entity=order, details={"changed_fields": form.changed_data, "generated_service_id": service.pk})
        log_event(request, AuditLog.Action.CREATE if service_created else AuditLog.Action.UPDATE, entity=service, details={"source_order_id": order.pk, "automatic": True})
        messages.success(request, "Pedido actualizado correctamente.")
        return redirect("order_detail", pk=order.pk)
    return render(request, "portal/entity_form.html", {"form": form, "title": f"Editar pedido {pk}", "cancel_url": reverse("order_detail", args=[pk]), "customer_lookup": True})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def order_deactivate(request, pk):
    order = get_object_or_404(CloudOrder.objects, pk=pk, is_active=True)
    if request.method == "POST":
        order.deactivate()
        log_event(request, AuditLog.Action.DEACTIVATE, entity=order)
        messages.success(request, "Pedido dado de baja.")
        return redirect("order_search")
    return render(request, "portal/confirm_deactivate.html", {"object": order, "title": "Dar de baja pedido", "cancel_url": reverse("order_detail", args=[pk])})


@login_required
def order_source_download(request, pk):
    order = get_object_or_404(CloudOrder.objects.select_related("customer"), pk=pk, is_active=True)
    if not customer_access_allowed(request, order.customer):
        raise PermissionDenied
    if not order.source_file:
        raise Http404
    log_event(request, AuditLog.Action.DOWNLOAD, entity=order, details={"file": order.source_original_name})
    response = FileResponse(order.source_file.open("rb"), as_attachment=True, filename=order.source_original_name or "ficha_alta.xlsx")
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _service_query(request, limit=True):
    role = role_for(request.user)
    searched = request.GET.get("buscar") == "1"
    qs = CloudService.active.none()
    criteria = {}
    error = ""
    if not searched:
        return qs, False, criteria, error
    ruc = request.GET.get("ruc", "").strip().upper()
    product = request.GET.get("producto", "").strip()
    subscription = request.GET.get("suscripcion", "").strip()
    provider = request.GET.get("proveedor", "").strip().upper()
    criteria = {"ruc": ruc, "producto": product, "suscripcion": subscription, "proveedor": provider}
    try:
        if role == UserProfile.Role.CLIENT:
            qs = CloudService.active.filter(customer=request.user.profile.customer, customer__is_active=True)
        elif role == UserProfile.Role.AGENT:
            if not re.fullmatch(r"[A-Za-z0-9]{11}", ruc):
                raise ValidationError("El Agente debe ingresar un RUC exacto.")
            if not Customer.active.filter(pk=ruc).exists():
                request.session.pop("agent_allowed_ruc", None)
                return CloudService.active.none(), True, criteria, error
            qs = CloudService.active.filter(customer_id=ruc, customer__is_active=True)
            request.session["agent_allowed_ruc"] = ruc
        else:
            if not any([ruc, product, subscription, provider]):
                raise ValidationError("Ingrese al menos un criterio de búsqueda.")
            qs = CloudService.active.all()
            if ruc:
                qs = qs.filter(customer_id__in=_split_rucs(ruc))
        if product:
            qs = qs.filter(product_code=product)
        if subscription:
            qs = qs.filter(subscription_name__icontains=subscription)
        if provider:
            qs = qs.filter(cloud_provider=provider)
    except ValidationError as exc:
        error = "; ".join(exc.messages)
        qs = CloudService.active.none()
    qs = qs.select_related("customer", "order")
    return (qs[:MAX_SEARCH_RESULTS] if limit else qs), True, criteria, error


@login_required
def service_search(request):
    qs, searched, criteria, error = _service_query(request)
    results = list(qs)
    if searched:
        log_event(request, AuditLog.Action.SEARCH, details={"entity": "CloudService", "criteria": criteria, "result_count": len(results), "error": error}, success=not bool(error), status_code=400 if error else 200)
    return render(request, "portal/service_search.html", {"results": results, "searched": searched, "search_error": error, "criteria": criteria, "providers": CloudOrder.Provider.choices})


@login_required
def service_export(request):
    qs, searched, criteria, error = _service_query(request, limit=False)
    if not searched or error:
        return HttpResponseBadRequest(error or "Debe ejecutar una búsqueda antes de exportar.")
    rows = [[s.pk, s.customer_id, s.customer.business_name, s.cloud_provider, s.product_code, s.concept_code, s.subscription_name, s.service_description, s.project_number, s.per_code, s.operation_start_date, s.operation_end_date, s.last_mmr_amount, s.record_status] for s in qs]
    log_event(request, AuditLog.Action.EXPORT, details={"entity": "CloudService", "criteria": criteria, "row_count": len(rows)})
    return excel_response("planta_servicios_cloud.xlsx", ["Secuencia", "Numero_RUC", "Razon_Social", "Proveedor", "Codigo_Producto", "Codigo_Concepto", "Suscripcion", "Descripcion", "Numero_Proyecto", "Codigo_PER", "Inicio_Operacion", "Fin_Operacion", "Ultimo_MMR", "Estado"], rows, "Planta")


@login_required
def service_detail(request, pk):
    service = get_object_or_404(CloudService.objects.select_related("customer", "order"), pk=pk, is_active=True)
    if not customer_access_allowed(request, service.customer):
        raise PermissionDenied
    log_event(request, AuditLog.Action.VIEW, entity=service)
    return render(request, "portal/service_detail.html", {"service": service})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def service_create(request):
    form = CloudServiceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            service = form.save()
            log_event(request, AuditLog.Action.CREATE, entity=service)
            messages.success(request, "Servicio cloud creado correctamente.")
            return redirect("service_detail", pk=service.pk)
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(request, "portal/entity_form.html", {"form": form, "title": "Crear servicio de planta", "cancel_url": reverse("service_search"), "customer_lookup": True})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def service_update(request, pk):
    service = get_object_or_404(CloudService.objects, pk=pk, is_active=True)
    form = CloudServiceForm(request.POST or None, instance=service)
    if request.method == "POST" and form.is_valid():
        try:
            service = form.save()
            log_event(request, AuditLog.Action.UPDATE, entity=service, details={"changed_fields": form.changed_data})
            messages.success(request, "Servicio actualizado correctamente.")
            return redirect("service_detail", pk=service.pk)
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(request, "portal/entity_form.html", {"form": form, "title": f"Editar servicio {pk}", "cancel_url": reverse("service_detail", args=[pk]), "customer_lookup": True})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def service_deactivate(request, pk):
    service = get_object_or_404(CloudService.objects, pk=pk, is_active=True)
    if request.method == "POST":
        service.deactivate()
        log_event(request, AuditLog.Action.DEACTIVATE, entity=service)
        messages.success(request, "Servicio dado de baja.")
        return redirect("service_search")
    return render(request, "portal/confirm_deactivate.html", {"object": service, "title": "Dar de baja servicio", "cancel_url": reverse("service_detail", args=[pk])})


@login_required
def consumption_list(request):
    role = role_for(request.user)
    searched = request.GET.get("buscar") == "1"
    ruc = request.GET.get("ruc", "").strip().upper()
    error = ""
    qs = ConsumptionFile.objects.none()
    if searched:
        try:
            if role == UserProfile.Role.CLIENT:
                qs = ConsumptionFile.objects.filter(customer=request.user.profile.customer, customer__is_active=True)
            elif role == UserProfile.Role.AGENT:
                if not re.fullmatch(r"[A-Za-z0-9]{11}", ruc):
                    raise ValidationError("El Agente debe ingresar un RUC exacto.")
                if not Customer.active.filter(pk=ruc).exists():
                    request.session.pop("agent_allowed_ruc", None)
                    qs = ConsumptionFile.objects.none()
                else:
                    qs = ConsumptionFile.objects.filter(customer_id=ruc, customer__is_active=True)
                    request.session["agent_allowed_ruc"] = ruc
            else:
                if not ruc:
                    raise ValidationError("Ingrese un RUC para consultar archivos de consumo.")
                qs = ConsumptionFile.objects.filter(customer_id__in=_split_rucs(ruc))
        except ValidationError as exc:
            error = "; ".join(exc.messages)
        log_event(request, AuditLog.Action.SEARCH, details={"entity": "ConsumptionFile", "ruc": ruc, "result_count": qs.count() if not error else 0, "error": error}, success=not bool(error), status_code=400 if error else 200)
    return render(request, "portal/consumption_list.html", {"files": qs.select_related("customer", "order")[:MAX_SEARCH_RESULTS], "searched": searched, "search_error": error, "ruc": ruc})


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def consumption_upload(request):
    form = ConsumptionUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        upload = form.cleaned_data["file"]
        item = form.save(commit=False)
        item.customer = form.customer_obj
        item.original_name = Path(upload.name).name[:255]
        item.sha256 = hash_uploaded_file(upload)
        item.size_bytes = upload.size
        item.uploaded_by = request.user
        item.save()
        log_event(request, AuditLog.Action.UPLOAD, entity=item, details={"filename": item.original_name, "sha256": item.sha256, "size": item.size_bytes})
        messages.success(request, "Archivo de consumo cargado correctamente.")
        return redirect(f"{reverse('consumption_list')}?buscar=1&ruc={item.customer_id or ''}")
    return render(request, "portal/entity_form.html", {"form": form, "title": "Cargar archivo de consumo Cloud", "cancel_url": reverse("consumption_list")})


@login_required
def consumption_download(request, pk):
    item = get_object_or_404(ConsumptionFile.objects.select_related("customer"), pk=pk)
    if item.customer and not customer_access_allowed(request, item.customer):
        raise PermissionDenied
    if not item.customer and role_for(request.user) not in {UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR}:
        raise PermissionDenied
    log_event(request, AuditLog.Action.DOWNLOAD, entity=item, details={"file": item.original_name})
    response = FileResponse(item.file.open("rb"), as_attachment=True, filename=item.original_name)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def consumption_export(request):
    role = role_for(request.user)
    if request.GET.get("buscar") != "1":
        return HttpResponseBadRequest("Debe ejecutar una búsqueda antes de exportar.")
    ruc = request.GET.get("ruc", "").strip().upper()
    if role == UserProfile.Role.CLIENT:
        qs = ConsumptionFile.objects.filter(customer=request.user.profile.customer, customer__is_active=True)
    elif role == UserProfile.Role.AGENT:
        if not re.fullmatch(r"[A-Za-z0-9]{11}", ruc) or not Customer.active.filter(pk=ruc).exists():
            return HttpResponseBadRequest("RUC inválido o inactivo.")
        request.session["agent_allowed_ruc"] = ruc
        qs = ConsumptionFile.objects.filter(customer_id=ruc, customer__is_active=True)
    else:
        try:
            qs = ConsumptionFile.objects.filter(customer_id__in=_split_rucs(ruc))
        except ValidationError as exc:
            return HttpResponseBadRequest(str(exc))
    rows = [[f.pk, f.customer_id, f.order_id, f.billing_period, f.original_name, f.size_bytes, f.uploaded_by.username if f.uploaded_by else "", f.created_at] for f in qs.select_related("uploaded_by")]
    log_event(request, AuditLog.Action.EXPORT, details={"entity": "ConsumptionFile", "ruc": ruc, "row_count": len(rows)})
    return excel_response("archivos_consumo.xlsx", ["ID", "RUC", "Pedido", "Periodo", "Archivo", "Bytes", "Cargado_por", "Fecha"], rows, "Consumos")


@require_roles(UserProfile.Role.ADMIN)
def user_list(request):
    users = User.objects.select_related("profile", "profile__customer").order_by("username")
    return render(request, "portal/user_list.html", {"users": users})


@require_roles(UserProfile.Role.ADMIN)
def user_export(request):
    users = User.objects.select_related("profile", "profile__customer").order_by("username")
    rows = [[u.username, u.first_name, u.last_name, u.email, u.profile.get_role_display(), u.profile.customer_id, u.is_active, u.last_login, u.date_joined] for u in users]
    log_event(request, AuditLog.Action.EXPORT, details={"entity": "User", "row_count": len(rows)})
    return excel_response("usuarios.xlsx", ["Usuario", "Nombres", "Apellidos", "Correo", "Rol", "RUC_vinculado", "Activo", "Ultimo_acceso", "Fecha_alta"], rows, "Usuarios")


@require_roles(UserProfile.Role.ADMIN)
def user_create(request):
    form = PortalUserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        log_event(request, AuditLog.Action.CREATE, entity=user, details={"role": user.profile.role})
        messages.success(request, "Usuario creado correctamente.")
        return redirect("user_list")
    return render(request, "portal/entity_form.html", {"form": form, "title": "Crear usuario", "cancel_url": reverse("user_list")})


@require_roles(UserProfile.Role.ADMIN)
def user_update(request, pk):
    user = get_object_or_404(User, pk=pk)
    form = PortalUserUpdateForm(request.POST or None, instance=user)
    if request.method == "POST" and form.is_valid():
        new_role = form.cleaned_data["role"]
        new_active = form.cleaned_data["is_active"]
        active_admins = UserProfile.objects.filter(role=UserProfile.Role.ADMIN, user__is_active=True).count()
        removes_admin = user.profile.role == UserProfile.Role.ADMIN and (new_role != UserProfile.Role.ADMIN or not new_active)
        if user == request.user and not new_active:
            form.add_error("is_active", "No puede desactivar su propia sesión administrativa.")
        elif removes_admin and active_admins <= 1:
            form.add_error(None, "No puede desactivar o degradar al último Administrador activo.")
        else:
            user = form.save()
            action = AuditLog.Action.DEACTIVATE if "is_active" in form.changed_data and not user.is_active else AuditLog.Action.UPDATE
            log_event(request, action, entity=user, details={"changed_fields": form.changed_data, "role": user.profile.role})
            messages.success(request, "Usuario actualizado correctamente.")
            return redirect("user_list")
    return render(request, "portal/entity_form.html", {"form": form, "title": f"Editar usuario {user.username}", "cancel_url": reverse("user_list")})


@require_roles(UserProfile.Role.ADMIN)
def audit_list(request):
    qs = AuditLog.objects.select_related("user")
    action = request.GET.get("accion", "").strip()
    username = request.GET.get("usuario", "").strip()
    if action:
        qs = qs.filter(action=action)
    if username:
        qs = qs.filter(username_snapshot__icontains=username)
    if action or username:
        log_event(request, AuditLog.Action.SEARCH, details={"entity": "AuditLog", "action": action, "username": username, "result_count": qs.count()})
    return render(request, "portal/audit_list.html", {"logs": qs[:500], "actions": AuditLog.Action.choices, "action": action, "username": username})


@require_roles(UserProfile.Role.ADMIN)
def audit_export(request):
    qs = AuditLog.objects.all()
    action = request.GET.get("accion", "").strip()
    username = request.GET.get("usuario", "").strip()
    if action:
        qs = qs.filter(action=action)
    if username:
        qs = qs.filter(username_snapshot__icontains=username)
    rows = [[l.created_at, l.username_snapshot, l.role_snapshot, l.ip_address, l.action, l.entity_type, l.entity_id, l.path, l.http_method, l.status_code, l.success, str(l.details)] for l in qs[:10000]]
    log_event(request, AuditLog.Action.EXPORT, details={"entity": "AuditLog", "row_count": len(rows)})
    return excel_response("auditoria.xlsx", ["Fecha", "Usuario", "Rol", "IP", "Accion", "Entidad", "ID", "Ruta", "Metodo", "HTTP", "Exito", "Detalle"], rows, "Auditoria")


@require_roles(UserProfile.Role.ADMIN, UserProfile.Role.OPERATOR)
def customer_lookup(request, ruc):
    customer = get_object_or_404(Customer.active, pk=ruc.upper())
    log_event(request, AuditLog.Action.SEARCH, entity=customer, details={"source": "api_customer_lookup"})
    return JsonResponse({
        "ruc": customer.ruc,
        "business_name": customer.business_name,
        "large_customer_code": customer.large_customer_code,
        "address": customer.address,
        "segment": customer.segment,
        "postal_code": customer.postal_code,
        "administrator_name": customer.administrator_name,
        "administrator_email": customer.administrator_email,
        "administrator_phone": customer.administrator_phone,
    })


def health(request):
    from django.db import connection
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return JsonResponse({"status": "ok"})
    except Exception:
        return JsonResponse({"status": "error"}, status=503)
