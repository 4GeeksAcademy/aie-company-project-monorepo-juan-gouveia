"""`uv run set-location <email> <local>`: asigna a una cuenta su local, o se lo quita (PR 5, D7).

Gerentes y usuarios solo registran órdenes del inventario de su local, y sin local no registran
ninguna (decisión D4). Es el equivalente de consola de `PUT /users/{id}` con `location_id`, para quien
opera el servidor, como `uv run create-admin`.

    uv run set-location ana@brasaland.com 3        # Medellín Envigado
    uv run set-location ana@brasaland.com ninguno  # quita el local

El local es un número del 1 al 14 (1–9 Colombia, 10–14 Florida; tabla `locations`). No toca el rol ni
la contraseña. Quitar el local solo se permite a un admin (PR 10): el país de las demás cuentas sale de él.
"""

import json
import sys

from pydantic import TypeAdapter, ValidationError

from app.domains.users import service
from app.domains.users.database import AuthStore, get_auth_db_path
from app.domains.users.exceptions import AccountRuleError
from app.domains.users.models import MAX_LOCATION_ID, MIN_LOCATION_ID, Email, UserUpdate

USAGE = "Uso: uv run set-location <email> <local del 1 al 14, o «ninguno» para quitarlo>"
NO_LOCATION = "ninguno"

_email_adapter = TypeAdapter(Email)


def _error(message: str) -> None:
    """Los errores van a stderr; stdout queda para el resultado."""
    print(message, file=sys.stderr)


def parse_location(text: str) -> int | None:
    """"3" → 3; "ninguno" → None. ValueError si no es un local del 1 al 14."""
    value = text.strip().lower()
    if value == NO_LOCATION:
        return None
    if not value.isdigit() or not MIN_LOCATION_ID <= int(value) <= MAX_LOCATION_ID:
        raise ValueError(f"El local debe ser un número del {MIN_LOCATION_ID} al {MAX_LOCATION_ID}, o «{NO_LOCATION}».")
    return int(value)


def main(argv: list[str], store: AuthStore | None = None) -> int:
    """Devuelve el código de salida: 0 si termina bien y 1 si hay un error (sin cambios)."""
    if len(argv) != 2:
        _error(USAGE)
        return 1
    try:
        email = _email_adapter.validate_python(argv[0])
    except ValidationError:
        _error(f"Email no válido: {argv[0]}. {USAGE}")
        return 1
    try:
        location_id = parse_location(argv[1])
    except ValueError as error:
        _error(f"{error} {USAGE}")
        return 1

    own_store = store is None
    if store is None:
        try:
            store = AuthStore.from_path(get_auth_db_path())
        except OSError as error:
            _error(f"No se puede abrir la base de usuarios: {error.strerror or error}.")
            return 1
    try:
        user = service.get_user_by_email(store, email)
        if user is None:
            _error(f"No existe ninguna cuenta con el email {email}. No se hizo ningún cambio.")
            return 1
        if user.location_id == location_id:
            print(f"{email} ya tenía {_describe(location_id)}. No se hizo ningún cambio.")
            return 0
        try:
            service.update_user(store, user.id, UserUpdate(location_id=location_id))
        except AccountRuleError as error:
            _error(f"{error.message} No se hizo ningún cambio.")
            return 1
        print(f"{email} ({user.role}) ahora tiene {_describe(location_id)}.")
        return 0
    except json.JSONDecodeError:
        _error("La base de usuarios no es un JSON válido y no se ha modificado. Revisa el archivo o restáuralo.")
        return 1
    except OSError as error:
        _error(f"No se pudo leer o escribir la base de usuarios: {error.strerror or error}.")
        return 1
    finally:
        if own_store:
            store.close()


def _describe(location_id: int | None) -> str:
    return "ningún local asignado" if location_id is None else f"el local {location_id}"


def run() -> int:
    """Punto de entrada de `uv run set-location` (el código devuelto es el de salida del proceso)."""
    print(f"Base de usuarios: {get_auth_db_path()}")
    return main(sys.argv[1:])
