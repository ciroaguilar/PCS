# Informe de validación técnica

Fecha: 24 de julio de 2026

## Resultado

El paquete fue sometido a comprobaciones estáticas y de lectura real de los tres archivos Excel recibidos.

### Comprobaciones superadas

- Compilación sintáctica de 26 archivos Python mediante `compileall` y análisis AST.
- Estructura válida de `docker-compose.yml`.
- Sintaxis válida de los scripts POSIX `entrypoint.sh` y `scripts/security_check.sh`.
- Verificación de 35 referencias de rutas usadas en plantillas, sin nombres de URL faltantes.
- Búsqueda estática sin `eval`, `exec`, `csrf_exempt`, `mark_safe`, `shell=True` ni deserialización Pickle.
- Generación segura y comprobada del archivo `.env` mediante `scripts/generate_env.py`.
- Validación de las reglas de importación con los Excel reales:
  - 121 clientes en `Ficha_Clientes.xlsx`.
  - Pedido Azure para RUC `20100076072` en la ficha multicloud.
  - 144 filas útiles en planta.
  - 138 combinaciones únicas RUC + producto + suscripción.
  - 6 filas duplicadas excedentes detectadas.
  - 126 RUC únicos en planta y 10 RUC que no estaban en el maestro de clientes.
  - Resultado esperado después del bootstrap: 131 clientes, 1 pedido y 139 servicios de planta.

### Controles revisados en código

- Autorización por rol y por RUC en búsquedas, consultas y descargas.
- Baja lógica de maestros.
- Auditoría de operaciones sensibles.
- Protección CSRF, cookies seguras, CSP y cabeceras defensivas.
- Hash Argon2 y política mínima de contraseña.
- Bloqueo temporal por intentos fallidos.
- Validación de XLSX/CSV, límite de tamaño, detección de macros, enlaces externos y ZIP bombs.
- Nombres físicos aleatorios y descarga autenticada de archivos.
- Escape de fórmulas en exportaciones Excel.
- Contenedores sin privilegios, PostgreSQL no publicado y acceso web solo por HTTPS local.
- Dependencias con mínimos de seguridad: Django 5.2.16 y sqlparse 0.5.4.

## Validaciones que deben ejecutarse en la laptop destino

El entorno de construcción no permitió instalar las dependencias desde su registro de paquetes, por lo que no se ejecutaron aquí el arranque completo de Django, PostgreSQL y Caddy. En la laptop destino ejecute:

```bash
python scripts/generate_env.py
docker compose up --build
```

Después, dentro del proyecto:

```bash
docker compose exec web python manage.py check --deploy
docker compose exec web python manage.py test
```

Para una revisión previa al ethical hacking:

```bash
# En un entorno virtual de desarrollo
pip install -r requirements-dev.txt
./scripts/security_check.sh
```

Finalmente debe realizarse un DAST autenticado y un pentest independiente con usuarios de los cuatro perfiles. El código reduce riesgos conocidos, pero ningún proyecto puede garantizar la aprobación de un ethical hacking antes de ejecutar la evaluación sobre el entorno desplegado.
