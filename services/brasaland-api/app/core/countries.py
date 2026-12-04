"""Países de Brasaland y el permiso de ver cada uno (PR 10, permisos por país).

El código canónico es el del inventario, los locales, el reporte semanal y la telemetría: `CO` (Colombia)
y `US` (Florida). El directorio de proveedores guarda `"Colombia"` / `"USA"`, los valores de su briefing, y
se traduce con `SUPPLIER_COUNTRY_CODES` al comprobar permisos; sus datos no cambian.

Un recurso de otro país pedido por su ID responde 403 `country_not_allowed` con el texto que fijó el
desarrollador (D2). Las listas se limitan a los países visibles de la cuenta (`scope_country`); los
calcula `app.domains.auth.dependencies.get_visible_countries`.

Compras (`procurement`) no puede importar `auth` (regla de fronteras entre dominios): `app/main.py` guarda
los países visibles en `request.state` al registrar su router, y el router los lee con `request_countries`.
"""

from collections.abc import Sequence
from typing import Literal

from fastapi import Request

from app.core.errors import ApiError

CountryCode = Literal["CO", "US"]
COUNTRY_CODES: tuple[CountryCode, ...] = ("CO", "US")

# Directorio de proveedores (briefing) → código canónico, y al revés.
SUPPLIER_COUNTRY_CODES: dict[str, CountryCode] = {"Colombia": "CO", "USA": "US"}
CODE_SUPPLIER_COUNTRIES: dict[CountryCode, str] = {code: name for name, code in SUPPLIER_COUNTRY_CODES.items()}

COUNTRY_NOT_ALLOWED_MESSAGE = "Estás intentando ver información no correspondiente a tu región"


def country_not_allowed() -> ApiError:
    return ApiError(403, "country_not_allowed", COUNTRY_NOT_ALLOWED_MESSAGE)


COUNTRY_NOT_ASSIGNED_MESSAGE = (
    "Tu cuenta no tiene un local asignado, así que no tiene país. Pide a un administrador que te asigne tu local."
)


def country_not_assigned() -> ApiError:
    return ApiError(403, "country_not_assigned", COUNTRY_NOT_ASSIGNED_MESSAGE)


def ensure_country_visible(country: str, visible: Sequence[str]) -> None:
    """403 `country_not_allowed` si `country` (código canónico) no está entre los países visibles."""
    if country not in visible:
        raise country_not_allowed()


def scope_country(requested: str | None, visible: Sequence[str]) -> CountryCode | None:
    """El país al que se limita una lista: None si la cuenta ve todos y no pidió ninguno.

    - Pidió un país: 403 `country_not_allowed` si no lo ve; si lo ve, ese.
    - No pidió ninguno: None si ve todos, o el único que ve. Sin ninguno (cuenta sin local), 403
      `country_not_assigned`.
    """
    if requested is not None:
        ensure_country_visible(requested, visible)
        return requested  # type: ignore[return-value]
    if all(code in visible for code in COUNTRY_CODES):
        return None
    if not visible:
        raise country_not_assigned()
    return visible[0]  # type: ignore[return-value]


def request_countries(request: Request) -> list[CountryCode]:
    """Los países visibles que `app/main.py` dejó en `request.state` (lo usa compras)."""
    return request.state.visible_countries
