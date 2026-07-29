# Informe de reconocimiento de archivos

| Archivo | Hallazgo |
|---|---|
| `Ficha_Clientes.xlsx` | Hoja `Clientes` con 121 registros y 12 columnas. La hoja vertical `Cliente` enriquece el RUC 20100076072 con contactos y código postal. |
| `Ficha de Alta Multicloud.xlsx` | Hoja vertical `FichaAlta` con un pedido Azure para el RUC 20100076072. Incluye hojas auxiliares `Planta`, `Clientes` y `Variables`. |
| `Planta Servicios Cloud.xlsx` | 999 filas físicas, de las cuales 144 tienen RUC; 126 RUC únicos. Hay 5 claves duplicadas que representan 6 filas excedentes bajo la regla RUC+Producto+Suscripción. |

## Decisiones de carga

- Se importan 121 clientes del maestro.
- Se crean 10 clientes que aparecen en planta y no aparecen en el maestro para conservar las llaves foráneas.
- Se omiten las 6 filas excedentes duplicadas de planta sin alterar sus valores para fabricar claves artificiales.
- El pedido de la ficha de alta crea automáticamente un servicio de planta Azure vinculado.
- La codificación proveedor/producto/concepto se toma de los requisitos funcionales, no de la tabla auxiliar cruzada de `Variables`.
