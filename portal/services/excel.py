import hashlib
import io
import re
from datetime import date, datetime
from email.utils import parseaddr
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

DANGEROUS_PREFIXES = ("=", "+", "-", "@")
ALLOWED_XLSX_EXTENSIONS = {".xlsx"}
ALLOWED_CONSUMPTION_EXTENSIONS = {".xlsx", ".csv"}


def text(value, max_length=None):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    result = str(value).strip()
    if max_length:
        result = result[:max_length]
    return result




def email_text(value):
    raw = text(value, 500)
    if not raw:
        return ""
    parsed = parseaddr(raw)[1].strip().lower()
    return parsed[:254] if "@" in parsed else ""

def decimal_or_none(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def date_or_none(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(raw).date()
    except ValueError:
        return None


def bool_or_none(value):
    raw = text(value).casefold()
    if raw in {"sí", "si", "s", "true", "1", "yes"}:
        return True
    if raw in {"no", "n", "false", "0"}:
        return False
    return None


def hash_uploaded_file(uploaded_file):
    digest = hashlib.sha256()
    uploaded_file.seek(0)
    for chunk in iter(lambda: uploaded_file.read(1024 * 1024), b""):
        digest.update(chunk)
    uploaded_file.seek(0)
    return digest.hexdigest()


def _validate_size(uploaded_file):
    size = getattr(uploaded_file, "size", None)
    if size is not None and size > settings.PORTAL_MAX_UPLOAD_BYTES:
        raise ValidationError("El archivo supera el tamaño máximo permitido de 10 MB.")


def validate_xlsx(uploaded_file):
    _validate_size(uploaded_file)
    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in ALLOWED_XLSX_EXTENSIONS:
        raise ValidationError("Solo se permiten archivos .xlsx sin macros.")
    uploaded_file.seek(0)
    if uploaded_file.read(4) != b"PK\x03\x04":
        uploaded_file.seek(0)
        raise ValidationError("El contenido no corresponde a un archivo XLSX válido.")
    uploaded_file.seek(0)
    try:
        with ZipFile(uploaded_file) as archive:
            total_uncompressed = 0
            for info in archive.infolist():
                total_uncompressed += info.file_size
                if total_uncompressed > 80 * 1024 * 1024:
                    raise ValidationError("El XLSX descomprimido excede el límite de seguridad.")
                if info.compress_size and info.file_size / info.compress_size > 200:
                    raise ValidationError("El XLSX presenta una relación de compresión no permitida.")
                lowered = info.filename.lower()
                if any(token in lowered for token in ("vbaproject.bin", "xl/embeddings/", "xl/externallinks/")):
                    raise ValidationError("El XLSX contiene macros, objetos o vínculos externos no permitidos.")
    except BadZipFile as exc:
        raise ValidationError("El archivo XLSX está dañado.") from exc
    finally:
        uploaded_file.seek(0)


def validate_consumption_file(uploaded_file):
    _validate_size(uploaded_file)
    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in ALLOWED_CONSUMPTION_EXTENSIONS:
        raise ValidationError("Solo se permiten archivos .xlsx o .csv.")
    if ext == ".xlsx":
        validate_xlsx(uploaded_file)
    else:
        uploaded_file.seek(0)
        sample = uploaded_file.read(8192)
        uploaded_file.seek(0)
        if b"\x00" in sample:
            raise ValidationError("El CSV contiene datos binarios no permitidos.")
        try:
            sample.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValidationError("El CSV debe estar codificado en UTF-8.") from exc


def safe_excel_value(value):
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value).replace(tzinfo=None)
        return value
    if isinstance(value, str) and value.startswith(DANGEROUS_PREFIXES):
        return "'" + value
    return value


def excel_response(filename, headers, rows, sheet_name="Datos"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name[:31]
    sheet.freeze_panes = "A2"
    sheet.append([safe_excel_value(h) for h in headers])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
    widths = [len(str(h)) for h in headers]
    for row in rows:
        clean = [safe_excel_value(v) for v in row]
        sheet.append(clean)
        for idx, value in enumerate(clean):
            widths[idx] = min(max(widths[idx], len(str(value or ""))), 45)
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(idx)].width = max(12, width + 2)
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def load_workbook_secure(source, read_only=True):
    if hasattr(source, "seek"):
        validate_xlsx(source)
        source.seek(0)
    return load_workbook(source, read_only=read_only, data_only=True, keep_links=False)


def parse_customers(source):
    workbook = load_workbook_secure(source)
    if "Clientes" not in workbook.sheetnames:
        raise ValidationError("No se encontró la hoja 'Clientes'.")
    sheet = workbook["Clientes"]
    rows = sheet.iter_rows(values_only=True)
    headers = [text(v) for v in next(rows)]
    index = {h: i for i, h in enumerate(headers)}
    result = []
    for row_number, row in enumerate(rows, start=2):
        ruc = text(row[index["Numero_RUC"]]) if "Numero_RUC" in index else ""
        if not ruc:
            continue
        result.append({
            "row_number": row_number,
            "ruc": ruc,
            "large_customer_code": text(row[index.get("Codigo_Gran_Cliente", -1)]) if "Codigo_Gran_Cliente" in index else "",
            "business_name": text(row[index.get("Razon_Social", -1)], 255) if "Razon_Social" in index else "",
            "address": text(row[index.get("Direccion", -1)]) if "Direccion" in index else "",
            "segment": text(row[index.get("Segmento", -1)], 100) if "Segmento" in index else "",
            "postal_code": text(row[index.get("Codigo_Postal", -1)], 20) if "Codigo_Postal" in index else "",
            "administrator_name": text(row[index.get("Nombre_del_administrador", -1)], 150) if "Nombre_del_administrador" in index else "",
            "administrator_email": email_text(row[index.get("e-mail_del_administrador", -1)]) if "e-mail_del_administrador" in index else "",
            "administrator_phone": text(row[index.get("Telefono_de_contacto_cliente", -1)], 50) if "Telefono_de_contacto_cliente" in index else "",
            "billing_contact_name": text(row[index.get("Nombre_Contacto_Facturacion", -1)], 150) if "Nombre_Contacto_Facturacion" in index else "",
            "billing_contact_email": email_text(row[index.get("e-mail_Contacto_Facturacion", -1)]) if "e-mail_Contacto_Facturacion" in index else "",
            "billing_contact_phone": text(row[index.get("Teléfono_Contacto_Facturacion", -1)], 50) if "Teléfono_Contacto_Facturacion" in index else "",
            "data_source": "FICHA_CLIENTES",
        })
    if "Cliente" in workbook.sheetnames:
        vertical = {}
        for key, value in workbook["Cliente"].iter_rows(min_col=1, max_col=2, values_only=True):
            if key:
                vertical[text(key)] = value
        sample_ruc = text(vertical.get("Numero_RUC"))
        for item in result:
            if item["ruc"] == sample_ruc:
                item.update({
                    "large_customer_code": text(vertical.get("Codigo_Gran_Cliente")) or item["large_customer_code"],
                    "business_name": text(vertical.get("Razon_Social"), 255) or item["business_name"],
                    "address": text(vertical.get("Direccion")) or item["address"],
                    "segment": text(vertical.get("Segmento"), 100) or item["segment"],
                    "postal_code": text(vertical.get("Codigo_Postal"), 20),
                    "administrator_name": text(vertical.get("Nombre_del_administrador"), 150),
                    "administrator_email": email_text(vertical.get("e-mail_del_administrador")),
                    "administrator_phone": text(vertical.get("Telefono_de_contacto_cliente"), 50),
                    "billing_contact_name": text(vertical.get("Nombre_Contacto_Facturacion"), 150),
                    "billing_contact_email": email_text(vertical.get("e-mail_Contacto_Facturacion")),
                    "billing_contact_phone": text(vertical.get("Teléfono_Contacto_Facturacion"), 50),
                })
                break
    workbook.close()
    return result


def parse_order(source):
    workbook = load_workbook_secure(source)
    if "FichaAlta" not in workbook.sheetnames:
        raise ValidationError("No se encontró la hoja 'FichaAlta'.")
    sheet = workbook["FichaAlta"]
    cell = lambda ref: sheet[ref].value
    data = {
        "cloud_service": text(cell("C3")).upper(),
        "subscription_name": text(cell("C4"), 255),
        "domain_name": text(cell("C5"), 255),
        "wholesaler": text(cell("C6"), 100),
        "cloud_service_type": text(cell("C7"), 100),
        "customer_type": text(cell("C8"), 100),
        "order_type": text(cell("C9"), 150),
        "account_type": text(cell("C10"), 100),
        "per_code": text(cell("C11"), 60),
        "customer_ruc": text(cell("C12")),
        "scheduled_end_date": date_or_none(cell("C21")),
        "contracted_service": text(cell("C22"), 150),
        "payment_mode": text(cell("C23"), 150),
        "additional_payment_mode": text(cell("C24"), 150),
        "estimated_monthly_usd": decimal_or_none(cell("C25")),
        "billing_threshold_usd": decimal_or_none(cell("C26")),
        "came_from_other_provider": bool_or_none(cell("C27")),
        "came_from_credit_card": bool_or_none(cell("C28")),
        "existing_account_id": text(cell("C29"), 255),
        "enablement_type": text(cell("C30"), 180),
        "billing_name": text(cell("C32"), 150),
        "billing_email": email_text(cell("C33")),
        "billing_phone": text(cell("C34"), 50),
        "payg_cost_pvp": decimal_or_none(cell("C36")),
        "payg_price_pvp": decimal_or_none(cell("C37")),
        "ri1y_cost_pvp": decimal_or_none(cell("C39")),
        "ri1y_price_pvp": decimal_or_none(cell("C40")),
        "ri3y_cost_pvp": decimal_or_none(cell("C42")),
        "ri3y_price_pvp": decimal_or_none(cell("C43")),
        "marketplace_cost_pvp": decimal_or_none(cell("C45")),
        "marketplace_price_pvp": decimal_or_none(cell("C46")),
    }
    workbook.close()
    if data["cloud_service"] == "HUAWEI":
        data["cloud_service"] = "HUAWEI CLOUD"
    if data["cloud_service"] not in {"AZURE", "AWS", "GCP", "HUAWEI CLOUD"}:
        raise ValidationError("El proveedor cloud de la ficha no es válido.")
    if len(data["customer_ruc"]) != 11:
        raise ValidationError("El RUC de la ficha de alta no tiene 11 caracteres.")
    return data


def provider_from_product(product_code):
    return {
        "537045": "HUAWEI CLOUD",
        "374579": "AWS",
        "373752": "AZURE",
        "537049": "GCP",
    }.get(text(product_code))


def parse_plant(source):
    workbook = load_workbook_secure(source)
    if "Planta" not in workbook.sheetnames:
        raise ValidationError("No se encontró la hoja 'Planta'.")
    sheet = workbook["Planta"]
    rows = sheet.iter_rows(values_only=True)
    headers = [text(v) for v in next(rows)]
    idx = {name: pos for pos, name in enumerate(headers)}
    def value(row, name):
        pos = idx.get(name)
        return row[pos] if pos is not None and pos < len(row) else None
    result = []
    for row_number, row in enumerate(rows, start=2):
        ruc = text(value(row, "Numero_RUC"))
        if not ruc:
            continue
        product = text(value(row, "Codigo_Producto"))
        provider = provider_from_product(product)
        if not provider:
            continue
        result.append({
            "row_number": row_number,
            "customer_ruc": ruc,
            "customer_defaults": {
                "large_customer_code": text(value(row, "Codigo_Gran_Cliente"), 30),
                "business_name": text(value(row, "Razon_Social"), 255) or f"Cliente {ruc}",
                "address": text(value(row, "Direccion")),
                "segment": "Empresas",
                "data_source": "PLANTA",
            },
            "cloud_provider": provider,
            "wholesaler": text(value(row, "Mayorista"), 100),
            "cloud_service_type": text(value(row, "Tipo_Servicio_Nube"), 100),
            "product_code": product,
            "concept_code": text(value(row, "Codigo_Concepto")),
            "subscription_name": text(value(row, "Nombre_Suscripcion"), 255),
            "service_description": text(value(row, "DescripcionServicio"), 255),
            "project_number": text(value(row, "Numero_Proyecto"), 80),
            "per_code": text(value(row, "Codigo_per"), 80),
            "activation_date": date_or_none(value(row, "Fecha_Alta")),
            "operation_start_date": date_or_none(value(row, "Fecha_Inicio_Operacion")),
            "term_months": int(value(row, "Plazo_meses")) if value(row, "Plazo_meses") not in (None, "") else None,
            "operation_end_date": date_or_none(value(row, "Fecha_Fin_Operacion")),
            "total_amount": decimal_or_none(value(row, "Importe_Total")),
            "last_mmr_amount": decimal_or_none(value(row, "Monto_Ultimo_MMR")),
            "last_mmr_date": date_or_none(value(row, "Fecha_Ultimo_MMR")),
            "payg_cost_pvp": decimal_or_none(value(row, "PAYG_Costo_ PVP")),
            "payg_price_pvp": decimal_or_none(value(row, "PAYG_Precio_PVP")),
            "ri1y_cost_pvp": decimal_or_none(value(row, "RI1Y_Costo_ PVP")),
            "ri1y_price_pvp": decimal_or_none(value(row, "RI1Y_Precio_PVP")),
            "ri3y_cost_pvp": decimal_or_none(value(row, "RI3Y_Costo_ PVP")),
            "ri3y_price_pvp": decimal_or_none(value(row, "RI3Y_Precio_PVP")),
            "marketplace_cost_pvp": decimal_or_none(value(row, "MP_Costo_ PVP")),
            "marketplace_price_pvp": decimal_or_none(value(row, "MP_Precio_PVP")),
            "contact_phone": text(value(row, "Teléfono"), 50),
            "registration": text(value(row, "Inscripción"), 100),
            "project_jp": text(value(row, "Proy_JP"), 120),
            "project_jp_phone": text(value(row, "Proy_JP_telefono"), 50),
            "project_jp_email": email_text(value(row, "Proy_JP_email")),
            "project_bm": text(value(row, "Proy_BM"), 120),
            "project_bm_phone": text(value(row, "Proy_BM_telefono"), 50),
            "project_bm_email": email_text(value(row, "Proy_BM_email")),
            "project_sm": text(value(row, "Proy_SM"), 120),
            "project_sm_phone": text(value(row, "Proy_SM_telefono"), 50),
            "project_sm_email": email_text(value(row, "Proy_SM_email")),
            "report_type": text(value(row, "Tipo_Informe"), 100),
            "observations": text(value(row, "Observaciones")),
            "record_status": text(value(row, "Estado_Registro"), 60),
        })
    workbook.close()
    return result
