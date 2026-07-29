# Seguridad y preparación para ethical hacking

## Controles incorporados

### Autenticación y sesión

- Hash Argon2 como primera opción.
- Validadores de contraseña de Django y longitud mínima de 12.
- Recuperación de contraseña con token temporal de 30 minutos.
- Respuesta uniforme en recuperación para reducir enumeración de cuentas.
- Límite de cinco intentos y bloqueo temporal de 15 minutos para acceso y recuperación.
- Cookies `Secure`, `HttpOnly` y `SameSite=Strict`.
- Sesión de una hora y cierre al terminar el navegador.

### Autorización

- Validación en cada vista y descarga, no solo en la interfaz.
- Cliente restringido al RUC asociado a su perfil.
- Agente restringido al último RUC exacto buscado; no existe endpoint de listado global para ese rol.
- Operador y Administrador con CRUD de maestros.
- Auditoría y gestión de usuarios exclusivas del Administrador.
- Baja lógica para preservar trazabilidad.

### Aplicación web

- ORM de Django para consultas parametrizadas.
- CSRF habilitado en formularios de cambio.
- CSP restrictiva sin JavaScript en línea.
- `X-Frame-Options: DENY`, `nosniff`, política de referer y permisos del navegador bloqueados.
- HTTPS local mediante Caddy y HSTS en el proxy.
- `DEBUG=false` en el despliegue Docker.
- Mensajes de error sin trazas para el usuario.

### Archivos y Excel

- Máximo 10 MB.
- Validación de extensión y firma ZIP de XLSX.
- Límite de descompresión para reducir ZIP bombs.
- Rechazo de macros, objetos incrustados y enlaces externos.
- Nombres físicos aleatorios fuera del webroot.
- Descarga únicamente después de autorización y con auditoría.
- Escape de valores iniciados con `=`, `+`, `-` o `@` en exportaciones para reducir CSV/Excel Formula Injection.
- Hash SHA-256 y nombre original registrados.

### Infraestructura

- Aplicación ejecutada como usuario no root.
- Filesystem del contenedor web en modo lectura, salvo volúmenes/tmpfs necesarios.
- Capacidades Linux eliminadas y `no-new-privileges`.
- PostgreSQL sin publicar puertos al host.
- Aplicación no publicada directamente; solo Caddy expone `127.0.0.1:8443`.
- Secretos fuera de la imagen mediante `.env`.

## Casos mínimos de pentest

1. Acceder a otro RUC modificando URL, parámetros o IDs con cada rol.
2. Reutilizar enlaces directos después de cerrar sesión o cambiar de RUC como Agente.
3. Forzar búsquedas vacías, comodines extensos o más de 100 RUC.
4. Probar SQLi, XSS reflejado/almacenado y SSTI en todos los campos.
5. Manipular CSRF, cookies, encabezados proxy y fijación de sesión.
6. Subir archivos renombrados, macros, ZIP bombs, enlaces externos y archivos mayores al límite.
7. Intentar descargar archivos por ID incremental.
8. Verificar que exportaciones respeten el alcance del rol y escapen fórmulas.
9. Probar enumeración de usuarios en login y recuperación.
10. Validar bloqueo, expiración de token y política de contraseñas.
11. Revisar que cada búsqueda, consulta, cambio, baja, carga y descarga genere auditoría.
12. Ejecutar análisis de dependencias, SAST y configuración Docker.

## Antes de producción

- Sustituir el certificado local por uno corporativo confiable.
- Configurar SMTP seguro y evitar enlaces de recuperación en logs.
- Activar PostgreSQL con TLS si la base está en otro host.
- Rotar claves, contraseñas y credenciales de base.
- Crear migraciones versionadas y pipeline CI/CD.
- Centralizar logs, protegerlos contra alteración y definir retención.
- Añadir copias de seguridad cifradas y pruebas de restauración.
- Integrar identidad corporativa/MFA cuando esté disponible.
- Ejecutar `pip-audit`, Bandit, Ruff, pruebas Django y DAST autenticado.
- Aplicar parches del sistema operativo, Python, PostgreSQL, Caddy y dependencias.
