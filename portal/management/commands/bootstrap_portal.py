import os
from pathlib import Path
from django.contrib.auth.models import User
from django.core.files import File
from django.core.management.base import BaseCommand
from django.db import transaction
from portal.models import AuditLog, CloudOrder, CloudService, Customer, UserProfile
from portal.services.excel import hash_uploaded_file, parse_customers, parse_order, parse_plant
from portal.services.orders import sync_service_from_order

class Command(BaseCommand):
    help = "Carga la data inicial desde los tres archivos Excel y crea el administrador inicial."

    def add_arguments(self, parser):
        parser.add_argument("--data-dir", default=str(Path(__file__).resolve().parents[3] / "data"))
        parser.add_argument("--skip-data", action="store_true")

    def handle(self, *args, **options):
        data_dir = Path(options["data_dir"])
        self._create_admin()
        if options["skip_data"]:
            return
        clients_path = data_dir / "Ficha_Clientes.xlsx"
        order_path = data_dir / "Ficha de Alta Multicloud.xlsx"
        plant_path = data_dir / "Planta Servicios Cloud.xlsx"
        for path in (clients_path, order_path, plant_path):
            if not path.exists():
                self.stderr.write(self.style.WARNING(f"No se encontró {path}; se omite."))
        with transaction.atomic():
            client_stats = self._load_clients(clients_path) if clients_path.exists() else {"created": 0, "updated": 0}
            order_stats = self._load_order(order_path) if order_path.exists() else {"created": 0, "skipped": 0}
            plant_stats = self._load_plant(plant_path) if plant_path.exists() else {"created": 0, "updated": 0, "duplicates": 0, "missing_customers": 0}
        AuditLog.objects.create(
            action=AuditLog.Action.UPLOAD,
            entity_type="Bootstrap",
            details={"clients": client_stats, "orders": order_stats, "plant": plant_stats},
        )
        self.stdout.write(self.style.SUCCESS(f"Carga completada. Clientes={client_stats}; Pedidos={order_stats}; Planta={plant_stats}"))

    def _create_admin(self):
        username = os.getenv("PORTAL_ADMIN_USER", "admin")
        email = os.getenv("PORTAL_ADMIN_EMAIL", "admin@localhost")
        password = os.getenv("PORTAL_ADMIN_PASSWORD", "")
        if not password:
            self.stderr.write(self.style.WARNING("PORTAL_ADMIN_PASSWORD no está definido; no se crea administrador automáticamente."))
            return
        if len(password) < 12 or "CAMBIAR" in password.upper():
            raise ValueError("PORTAL_ADMIN_PASSWORD debe ser una contraseña real de al menos 12 caracteres")
        user, created = User.objects.get_or_create(username=username, defaults={"email": email, "is_staff": False, "is_superuser": False})
        user.email = email
        user.is_staff = False
        user.is_superuser = False
        if created or not user.has_usable_password():
            user.set_password(password)
        user.save()
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = UserProfile.Role.ADMIN
        profile.customer = None
        profile.save()
        self.stdout.write(self.style.SUCCESS(f"Administrador disponible: {username}"))

    def _load_clients(self, path):
        created = updated = 0
        for item in parse_customers(path):
            item.pop("row_number", None)
            _, was_created = Customer.objects.update_or_create(ruc=item.pop("ruc"), defaults={**item, "is_active": True, "deactivated_at": None})
            created += int(was_created)
            updated += int(not was_created)
        return {"created": created, "updated": updated}

    def _load_order(self, path):
        with path.open("rb") as handle:
            source = File(handle, name=path.name)
            digest = hash_uploaded_file(source)
            if CloudOrder.objects.filter(source_sha256=digest).exists():
                return {"created": 0, "skipped": 1}
            data = parse_order(source)
            ruc = data.pop("customer_ruc")
            customer = Customer.objects.get(pk=ruc)
            order = CloudOrder(customer=customer, source_mode=CloudOrder.SourceMode.EXCEL, source_original_name=path.name, source_sha256=digest, **data)
            source.seek(0)
            order.source_file.save(path.name, source, save=False)
            order.full_clean()
            order.save()
            service, _ = sync_service_from_order(order)
        return {"created": 1, "skipped": 0, "id": order.pk, "generated_service_id": service.pk}

    def _load_plant(self, path):
        created = updated = duplicates = missing_customers = 0
        seen = set()
        for item in parse_plant(path):
            row_number = item.pop("row_number")
            ruc = item.pop("customer_ruc")
            defaults = item.pop("customer_defaults")
            customer, customer_created = Customer.objects.get_or_create(ruc=ruc, defaults={**defaults, "is_active": True})
            missing_customers += int(customer_created)
            key = (ruc, item["product_code"], item["subscription_name"].casefold())
            if key in seen:
                duplicates += 1
                self.stderr.write(self.style.WARNING(f"Fila {row_number}: duplicado RUC+producto+suscripción omitido: {key}"))
                continue
            seen.add(key)
            service = CloudService.objects.filter(customer=customer, product_code=item["product_code"], subscription_name__iexact=item["subscription_name"]).first()
            if service:
                for field, value in item.items():
                    setattr(service, field, value)
                service.is_active = True
                service.deactivated_at = None
                service.full_clean()
                service.save()
                updated += 1
            else:
                service = CloudService(customer=customer, **item)
                service.full_clean()
                service.save()
                created += 1
        return {"created": created, "updated": updated, "duplicates": duplicates, "missing_customers": missing_customers}
