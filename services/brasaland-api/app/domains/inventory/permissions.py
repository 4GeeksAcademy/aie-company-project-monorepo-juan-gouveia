"""Quién puede mover el stock de cada local (PR 5, decisiones D4 y D5; brecha B10 del plan de telemetría).

- **Órdenes (entradas y salidas):** un admin, en cualquier local; un gerente o un usuario, solo en el
  local asignado a su cuenta (`User.location_id`). Sin local asignado, ninguna: el registro de cuentas
  es abierto, y una cuenta recién creada no debe poder mover el stock.
- **Mínimos de stock:** un admin, de cualquier local; un gerente, solo de su local. Un usuario, no
  (lo rechaza `require_manager_or_admin` antes de llegar aquí).

Se comprueba antes de leer la base: un 403 no dice nada del ingrediente ni del stock.
"""

from app.core.errors import ApiError
from app.domains.users.models import Role, User

LOCATION_NOT_ASSIGNED = (
    "Tu cuenta no tiene un local asignado, así que no puede registrar órdenes ni cambiar mínimos. "
    "Pide a un administrador que te asigne tu local."
)


def location_not_assigned() -> ApiError:
    return ApiError(403, "location_not_assigned", LOCATION_NOT_ASSIGNED)


def location_not_allowed(own: int) -> ApiError:
    return ApiError(
        403,
        "location_not_allowed",
        f"Tu cuenta solo puede trabajar con el local {own}.",
        details=[{"field": "location_id", "message": f"Solo puedes usar el local {own}."}],
    )


def ensure_can_use_location(user: User, location_id: int) -> None:
    """Un admin, en cualquier local; el resto, solo en el suyo. 403 si no."""
    if user.role == Role.ADMIN:
        return
    if user.location_id is None:
        raise location_not_assigned()
    if user.location_id != location_id:
        raise location_not_allowed(user.location_id)


def ensure_can_set_minimum(user: User, location_id: int) -> None:
    """Un admin, en cualquier local; un gerente, en el suyo; un usuario, nunca. 403 si no."""
    if user.role == Role.USER:
        raise ApiError(
            403, "forbidden", "Solo un administrador o el gerente del local pueden cambiar sus mínimos de stock."
        )
    ensure_can_use_location(user, location_id)
