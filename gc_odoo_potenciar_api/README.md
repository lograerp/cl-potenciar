# GC Odoo Potenciar API

API REST para crear asientos contables en Odoo 16 a partir de tipos de operación predefinidos. El sistema externo manda el código de la operación, el importe y el contacto; las cuentas, el diario y el lado de cada línea se configuran en Odoo.

- Instalación y configuración: [SETUP.md](SETUP.md)
- Uso de la documentación interactiva: [SWAGGER.md](SWAGGER.md)
- Historial de cambios: [CHANGELOG.md](CHANGELOG.md)

## Endpoints

| Método | Ruta | Uso |
|---|---|---|
| POST | `/api/v1/account-moves` | Crear un asiento |
| POST | `/api/v1/account-moves/batch` | Crear hasta 100 asientos |
| GET | `/api/v1/health` | Verificar que el servicio responde |
| GET, POST | `/api/v1/test` | Endpoint de prueba |
| GET | `/api/v1/docs` | Swagger UI |
| GET | `/api/v1/openapi.json` | Especificación OpenAPI 3.0 |

## Autenticación

Las peticiones POST llevan el token en el header, **no en el body**:

```
Authorization: Bearer <token>
```

Se acepta cualquiera de estos tokens, y la API opera con los permisos del usuario dueño:

- **API Key nativa de Odoo** (recomendada): la misma que se usa para la API externa (XML-RPC / JSON-RPC). Se genera con el usuario de la API en `Mi perfil > Seguridad de la cuenta > Nueva clave API`.
- **Token OAuth**: el valor del campo `oauth_access_token` del usuario.

## Crear un asiento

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
    "partner_name": "Cliente Ejemplo S.A.",
    "external_reference": "CASHIN-0001",
    "description": "Cash-In"
  }'
```

El resultado viene dentro de `result`:

```json
{
  "jsonrpc": "2.0",
  "id": null,
  "result": {
    "success": true,
    "move_id": 223,
    "move_name": "BRISB/2026/12/0001",
    "api_move_id": 136,
    "api_uuid": "a95e3e69-215b-4d9a-ad3b-ad7e76806121",
    "operation_type": "01",
    "message": "Account move created successfully",
    "authenticated_user": "admin"
  }
}
```

El asiento se crea en borrador. Mientras no se publique, `move_name` puede ser `/`; para identificarlo, usar `move_id`.

### Campos

| Campo | Requerido | Descripción |
|---|---|---|
| `database` | Sí | Nombre de la base de datos |
| `operation_type_code` | Sí | Código del tipo de operación |
| `amount` | Sí | Importe de la operación, en positivo y distinto de cero |
| `date` | Sí | Fecha del asiento: `YYYY-MM-DD` o `YYYY-MM-DD HH:MM:SS` |
| `partner_vat` | Según el tipo | CUIT/VAT del contacto principal. Obligatorio si el tipo tiene activo "Partner Requerido" |
| `partner_name` | No | Nombre del contacto principal, para crearlo si no existe |
| `secondary_partner_vat` | Según el tipo | CUIT/VAT del contacto secundario. Obligatorio si el tipo tiene alguna línea con contacto Secundario; se rechaza si no tiene ninguna |
| `secondary_partner_name` | No | Nombre del contacto secundario, para crearlo si no existe |
| `reversal` | No | `true` invierte el debe y el haber. Por defecto, `false` |
| `external_reference` | No | Referencia del sistema externo. Es única por base de datos, así que evita duplicados |
| `description` | No | Descripción de la operación |

Los contactos se buscan por `partner_vat` / `secondary_partner_vat`. Si no existen, se crean.

El campo `taxes` ya no se acepta: cada impuesto se manda como un movimiento aparte, con su propio `operation_type_code`.

## Reversiones

Para revertir una operación, mandar el mismo tipo e importe con `"reversal": true`. El asiento sale igual, pero con el debe y el haber invertidos en todas las líneas.

```json
{
  "database": "mi_empresa",
  "operation_type_code": "01",
  "amount": 1000.00,
  "date": "2026-12-30",
  "partner_vat": "30685141694",
  "reversal": true,
  "external_reference": "CASHIN-0001-REV"
}
```

| Cuenta | Normal | Con `reversal` |
|---|---|---|
| Banco Coinag CR ARS | Debe 1.000 | Haber 1.000 |
| Brisbane Recaudadora | Haber 1.000 | Debe 1.000 |

- El importe va siempre en positivo.
- `reversal` tiene que ser booleano: `"true"` o `1` se rechazan.
- La `external_reference` tiene que ser distinta de la del asiento original.
- El asiento es independiente: no queda vinculado ni conciliado con el original.

## Operaciones con dos contactos

Por defecto, todas las líneas usan el contacto principal. En una intertransferencia, las líneas configuradas con contacto **Secundario** usan `secondary_partner_vat`. Ver [cómo configurarlas](SETUP.md#contacto-secundario).

```json
{
  "database": "mi_empresa",
  "operation_type_code": "56",
  "amount": 2500.00,
  "date": "2026-12-30",
  "partner_vat": "30685141694",
  "secondary_partner_vat": "30685029959",
  "external_reference": "INTER-0001"
}
```

Con la línea del haber configurada como Secundario, el asiento queda así:

| Cuenta | Contacto | Debe | Haber |
|---|---|---|---|
| Brisbane Recaudadora | Principal | 2.500 | |
| Brisbane Recaudadora | Secundario | | 2.500 |

Si además se manda `"reversal": true`, se invierten los importes y cada línea conserva su contacto.

## Crear varios asientos

`database` va una sola vez y cada elemento de `moves` lleva los mismos campos que el endpoint individual:

```json
{
  "database": "mi_empresa",
  "moves": [
    {
      "operation_type_code": "01",
      "amount": 1500.00,
      "date": "2026-12-30",
      "partner_vat": "30685141694",
      "external_reference": "CASHIN-0002"
    },
    {
      "operation_type_code": "01",
      "amount": 1500.00,
      "date": "2026-12-30",
      "partner_vat": "30685141694",
      "reversal": true,
      "external_reference": "CASHIN-0002-REV"
    }
  ]
}
```

Cada movimiento se valida por separado. Si alguno falla, los demás se crean igual: `success` es `false` y el detalle está en `errors`, donde `index` es la posición en `moves`, desde 0.

```json
{
  "success": false,
  "summary": {"total_requested": 2, "successful": 1, "failed": 1},
  "created_moves": [
    {
      "index": 0,
      "move_id": 226,
      "move_name": "/",
      "api_move_id": 139,
      "operation_type": "01",
      "amount": 1500.0,
      "external_reference": "CASHIN-0002",
      "status": "processed"
    }
  ],
  "errors": [
    {"index": 1, "error": "Move 2: Invalid \"reversal\" value. Expected true or false"}
  ],
  "authenticated_user": "admin"
}
```

## Errores

Los errores de negocio responden HTTP 200 con `success: false` dentro de `result`, así que **no alcanza con mirar el código HTTP**.

| Mensaje | Causa |
|---|---|
| `Missing Authorization header. Use: Authorization: Bearer <token>` | Falta el header, o el token se mandó en el body |
| `Authentication failed: Invalid token or user not found` | Token inválido o usuario inactivo |
| `Authentication failed: Database not found` | La base indicada en `database` no existe |
| `Missing required parameters: database, operation_type_code, amount, date` | Falta un campo requerido o el importe es cero |
| `Invalid date format. Expected YYYY-MM-DD or YYYY-MM-DD HH:MM:SS, got: ...` | Formato de fecha incorrecto |
| `Operation type "..." not found or inactive` | El código no existe, está inactivo o es de otra compañía |
| `External reference "..." already exists in database ...` | La referencia ya se usó. En una reversión, mandar una propia |
| `partner_vat is required for this operation type` | El tipo exige contacto principal |
| `secondary_partner_vat is required for this operation type` | El tipo tiene líneas con contacto Secundario |
| `Operation type "..." has no lines for a secondary partner` | Se mandó un contacto secundario que ninguna línea usa |
| `Invalid "reversal" value. Expected true or false` | `reversal` no es booleano |
| `Auto-processing failed: ...` | Odoo no pudo crear el asiento. El movimiento queda registrado en estado Error y se puede reprocesar desde `Potenciar API > API Moves` |

## Ejemplo en Python

```python
import os

import requests

API_BASE = "http://localhost:8069/api/v1"
TOKEN = os.environ["POTENCIAR_API_TOKEN"]


def crear_asiento(**move):
    response = requests.post(
        f"{API_BASE}/account-moves",
        headers={"Authorization": f"Bearer {TOKEN}"},
        json={"database": "mi_empresa", **move},
        timeout=60,
    )
    response.raise_for_status()
    result = response.json()["result"]
    if not result["success"]:
        raise RuntimeError(result["error"])
    return result


asiento = crear_asiento(
    operation_type_code="01",
    amount=1000.00,
    date="2026-12-30",
    partner_vat="30685141694",
    external_reference="CASHIN-0003",
)
print(asiento["move_id"])
```

## Tipos de operación incluidos

Al instalar el módulo se crean 57 tipos, con códigos del `01` al `57`: entre otros, `01` Cash-In, `02` Cash-Out, `56` InterTransfer y `57` Cash-In Remunerado. Se consultan y editan en `Potenciar API > Tipos de Operación`.
