"""Dependencias de autenticación y permisos.

`get_current_user` es la pieza reutilizable que protege una ruta: basta con declararla como
dependencia (en el endpoint o al registrar un router) para que la ruta exija un token válido.

- Sin token, token mal formado, firma incorrecta, caducado, de un usuario que ya no existe o
  emitido antes del último cambio de contraseña → 401, con la cabecera `WWW-Authenticate: Bearer`.
- Token válido de una cuenta pendiente de aprobación (PR 7b) o desactivada, o acceso a un recurso
  ajeno → 403.

`get_visible_countries` da los países que puede ver la cuenta (PR 10): admin, todos; gerente, el de su local
más los que le abrió un admin (`extra_countries`); usuario, el de su local. Sin local, ninguno.
"""

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlmodel import Session

from app.core.config import API_PREFIX
from app.core.countries import COUNTRY_CODES, CountryCode
from app.core.database import get_db
from app.core.errors import ApiError
from app.core.security import InvalidTokenError, TokenExpiredError, decode_access_token_claims
from app.domains.auth.passwords import is_token_revoked
from app.domains.locations import service as locations_service
from app.domains.users.database import AuthStore
from app.domains.users.dependencies import get_auth_store
from app.domains.users.models import Role, User

# auto_error=False: los 401 se lanzan aquí, con el formato de errores y los mensajes de la API.
# tokenUrl es la ruta que usa el botón «Authorize» de /docs para pedir el token.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{API_PREFIX}/auth/login", auto_error=False)

BEARER_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def unauthorized(code: str, message: str) -> ApiError:
    return ApiError(401, code, message, headers=BEARER_CHALLENGE)


def forbidden(message: str) -> ApiError:
    return ApiError(403, "forbidden", message)


PENDING_APPROVAL_MESSAGE = "Tu cuenta está pendiente de aprobación."
INACTIVE_USER_MESSAGE = "Esta cuenta está desactivada. Contacta con un administrador."


def account_blocked(user: User) -> ApiError | None:
    """El 403 de una cuenta que no puede usar la API, o None si puede.

    Lo usan el login y `get_current_user`. Una cuenta pendiente también está inactiva; se comprueba antes
    para darle su propio mensaje (D5b): no la desactivó nadie, aún no la han aprobado.
    """
    if user.pending_approval:
        return ApiError(403, "pending_approval", PENDING_APPROVAL_MESSAGE)
    if not user.is_active:
        return ApiError(403, "inactive_user", INACTIVE_USER_MESSAGE)
    return None


def get_current_user(
    token: str | None = Depends(oauth2_scheme), store: AuthStore = Depends(get_auth_store)
) -> User:
    """Extrae el Bearer de la cabecera Authorization, valida el JWT y devuelve el usuario de TinyDB."""
    if not token:
        raise unauthorized(
            "not_authenticated", "Inicia sesión: falta el token de acceso (cabecera Authorization: Bearer <token>)."
        )
    try:
        claims = decode_access_token_claims(token)
    except TokenExpiredError:
        raise unauthorized("token_expired", "La sesión caducó. Inicia sesión de nuevo.") from None
    except InvalidTokenError:
        raise unauthorized("invalid_token", "El token de acceso no es válido.") from None

    user = store.users.get(claims.subject)
    if user is None:
        # Firma válida, pero el usuario se eliminó después de emitir el token.
        raise unauthorized("invalid_token", "El token de acceso no es válido.")
    if is_token_revoked(user, claims.issued_at):
        # La contraseña cambió después de emitir el token (AUTH-03): esa sesión ya no vale.
        raise unauthorized("session_revoked", "Tu contraseña cambió. Inicia sesión de nuevo.")
    blocked = account_blocked(user)
    if blocked is not None:
        raise blocked
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Para rutas solo de administración (por ejemplo, listar todos los usuarios)."""
    if user.role != Role.ADMIN:
        raise forbidden("Solo un administrador puede hacer esta operación.")
    return user


def require_manager_or_admin(user: User = Depends(get_current_user)) -> User:
    """Para lo que es de la dirección y los gerentes (matriz de permisos D6 del PR 7b): el reporte de
    negocio, las alertas de precio, las compras y los cambios en el directorio de proveedores."""
    if user.role not in (Role.ADMIN, Role.MANAGER):
        raise forbidden("Solo un administrador o un gerente puede hacer esta operación.")
    return user


def ensure_self_or_admin(current: User, user_id: str) -> None:
    """403 si el usuario intenta acceder a las credenciales de otro sin ser admin.

    Se comprueba antes de buscar el usuario, así un 403 no revela si ese ID existe.
    """
    if current.id != user_id and current.role != Role.ADMIN:
        raise forbidden("Solo puedes acceder a tu propia cuenta.")


def visible_countries(user: User, location_countries: dict[int, str]) -> list[CountryCode]:
    """Los países que ve `user`, en el orden de `COUNTRY_CODES`. `location_countries` es el país de cada local."""
    if user.role == Role.ADMIN:
        return list(COUNTRY_CODES)
    own = location_countries.get(user.location_id) if user.location_id is not None else None
    allowed = {own} if own is not None else set()
    if user.role == Role.MANAGER:
        allowed.update(user.extra_countries)
    return [code for code in COUNTRY_CODES if code in allowed]


def get_visible_countries(
    user: User = Depends(get_current_user), session: Session = Depends(get_db)
) -> list[CountryCode]:
    """Dependencia: los países visibles de la cuenta autenticada. Un admin no necesita el catálogo de locales;
    para el resto, si no se puede leer, responde el 503 `locations_unavailable`."""
    if user.role == Role.ADMIN:
        return list(COUNTRY_CODES)
    try:
        countries = locations_service.location_countries(session)
    except locations_service.LocationsUnavailable as error:
        raise locations_service.unavailable_response(error) from error
    return visible_countries(user, countries)



def remember_visible_countries(request: Request, countries: list[CountryCode] = Depends(get_visible_countries)) -> None:
    """Guarda los países visibles en `request.state` para los routers que no pueden importar `auth`
    (compras; ver `app.core.countries.request_countries`)."""
    request.state.visible_countries = countries
