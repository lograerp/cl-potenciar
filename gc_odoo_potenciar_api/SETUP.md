# Configuración de GC Odoo Potenciar API

## 1. Instalar el módulo

1. Copiar `gc_odoo_potenciar_api` a un directorio del `addons_path`.
2. Actualizar la lista de aplicaciones e instalar "GC Odoo Potenciar API".

Depende de `account`, `l10n_ar`, `web` y `auth_oauth`, que vienen con Odoo. No necesita paquetes de Python adicionales.

Para pasar a una versión nueva, actualizar el módulo y reiniciar Odoo:

```bash
odoo -d mi_empresa -u gc_odoo_potenciar_api --stop-after-init
```

Verificar que responda:

```bash
curl http://localhost:8069/api/v1/health
```

```json
{"status": "ok", "service": "Potenciar API", "timestamp": "2026-12-30 15:30:00"}
```

## 2. Preparar el usuario de la API

La API opera con los permisos del usuario dueño del token. Ese usuario necesita permisos para crear asientos contables y, si la API va a crear contactos nuevos, para crear contactos.

La forma recomendada de autenticarse es una API Key nativa de Odoo:

1. Iniciar sesión con el usuario de la API.
2. Ir a `Mi perfil > Seguridad de la cuenta > Nueva clave API`.
3. Copiar la clave: Odoo la muestra una sola vez.

También se acepta el token OAuth del usuario (campo `oauth_access_token`), si la base ya usa un proveedor OAuth.

## 3. Configurar los tipos de operación

Están en `Potenciar API > Tipos de Operación`. El módulo crea 57 al instalarse.

**Datos del tipo:**

| Campo | Uso |
|---|---|
| Código | Es el `operation_type_code` que manda la API. Único por compañía |
| Diario Contable | Diario de los asientos |
| Partner Requerido | Hace obligatorio `partner_vat` |

**Datos de cada línea:**

| Campo | Uso |
|---|---|
| Descripción | Etiqueta del apunte |
| Cuenta Contable | Cuenta del apunte |
| Debe/Haber | Lado de la línea. Con `reversal`, la API usa el opuesto |
| Contacto | Principal (por defecto) o Secundario |
| Tipo de Importe | Importe desde API: el total de la operación. Porcentaje del Total: el porcentaje indicado. Calculado: la diferencia que balancea el asiento, del lado que haga falta |

Al duplicar un tipo, la copia queda **sin código**. Hay que asignarle uno para poder usarla desde la API.

### Contacto secundario

Para operaciones entre dos contactos, como una intertransferencia:

1. Abrir el tipo de operación.
2. En la línea que corresponde al segundo contacto, poner **Contacto** en **Secundario**.
3. Guardar.

Desde ese momento, `secondary_partner_vat` es obligatorio para ese tipo. Coordinar el cambio con el sistema que llama a la API: los pedidos que no lo manden se rechazan. Al revés, si ninguna línea está en Secundario, se rechazan los pedidos que sí lo manden.

## 4. Probar

```bash
curl -X POST http://localhost:8069/api/v1/account-moves \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "database": "mi_empresa",
    "operation_type_code": "01",
    "amount": 1000.00,
    "date": "2026-12-30",
    "partner_vat": "30685141694",
    "partner_name": "Cliente Test",
    "external_reference": "PRUEBA-0001"
  }'
```

El asiento queda en borrador y el pedido se ve en `Potenciar API > API Moves`. Los movimientos procesados con éxito no se pueden eliminar, así que conviene probar en una base de desarrollo.

## Problemas frecuentes

La lista de errores de la API está en el [README](README.md#errores).

- **Las rutas `/api/v1/...` dan 404:** el módulo no está instalado en la base. Si el servidor tiene varias bases, revisar también el `dbfilter`.
- **Errores de columna inexistente después de actualizar el código:** falta actualizar el módulo con `-u gc_odoo_potenciar_api`.
- **La instalación se corta por cuentas o diarios que no coinciden:** un código que usa el módulo ya está ocupado por una cuenta o un diario con otro nombre. El mensaje indica cuáles.
