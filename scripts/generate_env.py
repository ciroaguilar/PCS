#!/usr/bin/env python3
"""Genera un archivo .env local con secretos aleatorios sin dependencias externas."""

from __future__ import annotations

import argparse
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / ".env.example"
OUTPUT = ROOT / ".env"


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera la configuración segura para el portal local.")
    parser.add_argument("--admin-user", default="admin")
    parser.add_argument("--admin-email", default="admin@localhost")
    parser.add_argument("--admin-password", help="Contraseña inicial; si se omite se genera una aleatoria.")
    parser.add_argument("--force", action="store_true", help="Sobrescribe un .env existente.")
    args = parser.parse_args()

    if OUTPUT.exists() and not args.force:
        raise SystemExit("Ya existe .env. Use --force únicamente si desea reemplazarlo.")
    if not TEMPLATE.exists():
        raise SystemExit("No se encontró .env.example.")

    admin_password = args.admin_password or secrets.token_urlsafe(20)
    if len(admin_password) < 12:
        raise SystemExit("La contraseña del administrador debe tener al menos 12 caracteres.")

    content = TEMPLATE.read_text(encoding="utf-8")
    replacements = {
        "CAMBIAR_por_password_aleatorio_de_32_caracteres": secrets.token_urlsafe(32),
        "CAMBIAR_por_clave_aleatoria_de_64_caracteres": secrets.token_urlsafe(64),
        "CAMBIAR_por_password_unico_de_16_o_mas_caracteres": admin_password,
        "PORTAL_ADMIN_USER=admin": f"PORTAL_ADMIN_USER={args.admin_user}",
        "PORTAL_ADMIN_EMAIL=admin@localhost": f"PORTAL_ADMIN_EMAIL={args.admin_email}",
    }
    for old, new in replacements.items():
        content = content.replace(old, new)

    OUTPUT.write_text(content, encoding="utf-8")
    try:
        os.chmod(OUTPUT, 0o600)
    except OSError:
        pass

    print(f"Configuración creada en: {OUTPUT}")
    print(f"Usuario administrador: {args.admin_user}")
    print(f"Contraseña inicial: {admin_password}")
    print("Guarde la contraseña en un gestor seguro y ejecute: docker compose up --build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
