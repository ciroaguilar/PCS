# Portal Cloud Seguro

MVP on-premise para gestionar clientes, pedidos multicloud, planta de servicios y archivos de consumo. Está construido con **Python/Django**, **PostgreSQL open source**, Docker y HTTPS local mediante Caddy.

## Alcance implementado

- Acceso con usuario/contraseña, recuperación por enlace temporal y hash Argon2.
- Cuatro perfiles: Administrador, Operador, Agente de Atención y Cliente.
- Búsquedas sin datos por defecto.
- Administrador/Operador: CRUD con baja lógica de clientes, pedidos y planta.
- Operador: búsqueda múltiple por RUC y búsqueda por razón social con `*`, `%` o `?`.
- Agente: búsqueda de un único cliente mediante RUC exacto; no puede listar todos los clientes.
- Cliente: acceso exclusivo al RUC vinculado a su cuenta.
- Cliente → pedidos Cloud → ficha de alta → servicios de planta.
- Alta manual o importación desde `Ficha de Alta Multicloud.xlsx`.
- Cada pedido nuevo crea o vincula automáticamente su registro de planta.
- Carga protegida de archivos de consumo `.xlsx` o `.csv`.
- Exportación a Excel de clientes, pedidos, planta, consumos y auditoría.
- Auditoría de búsquedas, consultas, creaciones, cambios, bajas, cargas, exportaciones, descargas, acceso y recuperación de contraseña.
- Archivos servidos mediante vistas autenticadas; no se publica el directorio `media`.

## Modelo principal

```mermaid
erDiagram
    CUSTOMER ||--o{ CLOUD_ORDER : tiene
    CUSTOMER ||--o{ CLOUD_SERVICE : posee
    CUSTOMER ||--o{ CONSUMPTION_FILE : genera
    CLOUD_ORDER ||--o{ CLOUD_SERVICE : origina
    CLOUD_ORDER ||--o{ CONSUMPTION_FILE : relaciona
    USER ||--|| USER_PROFILE : tiene
    CUSTOMER ||--o{ USER_PROFILE : vincula_cliente
    USER ||--o{ AUDIT_LOG : ejecuta
```

Regla de planta: `RUC + Codigo_Producto + Nombre_Suscripcion` no puede repetirse. Además, el modelo valida la combinación proveedor/producto/concepto:

| Proveedor | Código producto | Código concepto |
|---|---:|---:|
| Huawei Cloud | 537045 | 1623 |
| AWS | 374579 | 7167 |
| Azure | 373752 | 7164 |
| GCP | 537049 | 1623 |

La tabla auxiliar `Variables` del Excel de alta contiene dos códigos cruzados; el cargador usa la regla anterior indicada en los requisitos.

## Datos iniciales incluidos

Los tres archivos recibidos están en `data/` y se procesan automáticamente en el primer arranque:

- 121 clientes provenientes de `Ficha_Clientes.xlsx`.
- 10 clientes adicionales presentes solo en la planta, creados con los datos disponibles para conservar la integridad referencial.
- 1 pedido proveniente de `Ficha de Alta Multicloud.xlsx` y su servicio de planta vinculado.
- 144 filas útiles detectadas en `Planta Servicios Cloud.xlsx`; 6 filas duplicadas según la regla única se omiten y quedan reportadas en la salida del cargador y en la auditoría del bootstrap.

La carga es idempotente: reiniciar los contenedores no duplica los registros.

## Arranque en laptop

Requisitos: Docker Desktop o Docker Engine con Docker Compose.

Genere un `.env` con secretos aleatorios y una contraseña administrativa única:

```bash
python scripts/generate_env.py
```

El comando muestra la contraseña inicial una sola vez. Guárdela en un gestor seguro. También puede proporcionar una contraseña propia con `--admin-password`.

Luego ejecute:

```bash
docker compose up --build
```

Abra:

```text
https://localhost:8443
```

El certificado es emitido por la CA local de Caddy. Para evitar la advertencia del navegador, copie e instale su certificado raíz en el almacén de confianza del sistema:

```bash
docker cp portal-cloud-caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
```

El usuario inicial se toma de `PORTAL_ADMIN_USER` y `PORTAL_ADMIN_PASSWORD` en `.env`. Cambie esa contraseña antes de compartir el entorno.

## Recuperación de contraseña

En el modo inicial, el backend de correo escribe el enlace en los logs del contenedor:

```bash
docker compose logs -f web
```

Para uso real, configure SMTP en `.env`. El enlace expira en 30 minutos y la solicitud está limitada por IP/correo.

## Desarrollo sin Docker

PostgreSQL sigue siendo la base objetivo. Para pruebas aisladas puede habilitar SQLite explícitamente:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
export DB_ENGINE=sqlite
export DJANGO_DEBUG=true
python manage.py migrate --run-syncdb
python manage.py bootstrap_portal --data-dir data
python manage.py runserver
```

Este MVP usa `migrate --run-syncdb` para crear las tablas propias en el primer despliegue. Antes de evolucionar el esquema en un repositorio corporativo, genere y versione la migración inicial:

```bash
python manage.py makemigrations portal
python manage.py migrate
```

Consulte también [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md) para ver las comprobaciones ejecutadas sobre esta entrega.

## Pruebas y revisión de seguridad

Con las dependencias de desarrollo instaladas:

```bash
./scripts/security_check.sh
```

También debe ejecutarse un DAST autenticado, por ejemplo OWASP ZAP, con cuentas separadas para cada rol y una copia no productiva de la base. Revise especialmente control de acceso, IDOR, carga de archivos, CSRF, fijación de sesión, recuperación de contraseña, inyección SQL, XSS almacenado/reflejado y exportación de Excel.

## Respaldo

```bash
docker exec portal-cloud-db pg_dump -U cloudportal_app cloudportal > backup.sql
```

Los archivos se conservan en el volumen Docker `media`. Respalde también ese volumen y mantenga cifrado el equipo.

## Límite de responsabilidad

El código incorpora controles preventivos y una base de pruebas, pero **no es posible garantizar la aprobación de un ethical hacking sin ejecutar el análisis SAST/DAST, revisar la configuración del equipo y corregir los hallazgos del pentest**. Use `SECURITY.md` como checklist de endurecimiento antes de producción.
