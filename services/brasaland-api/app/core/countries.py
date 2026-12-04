"""Países de Brasaland y el permiso de ver cada uno (PR 10, permisos por país).

El código canónico es el del inventario, los locales, el reporte semanal y la telemetría: `CO` (Colombia)
y `US` (Florida). El directorio de proveedores guarda `"Colombia"` / `"USA"`, los valores de su briefing, y
se traduce con `SUPPLIER_COUNTRY_CODES` al comprobar permisos; sus datos no cambian.

Un recurso de otro país pedido por su ID responde 403 `country_not_allowed` con el texto que fijó el
desarrollador (D2).
"""

from typing import Literal

from app.core.errors import ApiError

CountryCode = Literal["CO", "US"]
COUNTRY_CODES: tuple[CountryCode, ...] = ("CO", "US")

# Directorio de proveedores (briefing) → código canónico, y al revés.
SUPPLIER_COUNTRY_CODES: dict[str, CountryCode] = {"Colombia": "CO", "USA": "US"}
CODE_SUPPLIER_COUNTRIES: dict[CountryCode, str] = {code: name for name, code in SUPPLIER_COUNTRY_CODES.items()}

COUNTRY_NOT_ALLOWED_MESSAGE = "Estás intentando ver información no correspondiente a tu región"


def country_not_allowed() -> ApiError:
    return ApiError(403, "country_not_allowed", COUNTRY_NOT_ALLOWED_MESSAGE)
