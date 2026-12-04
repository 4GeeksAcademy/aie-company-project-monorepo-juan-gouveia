"""Endpoints de gestión de usuarios (solo credenciales). Traducen HTTP y comprueban permisos;
las reglas están en service.py.

- `POST /users` es público: es el registro. La cuenta nace pendiente de aprobación y se avisa por correo
  a los admins activos (PR 7b, D4 y D4b).
- El resto exige token. Cada usuario solo accede a su propia cuenta; un admin, a todas (403 si no).
- Listar todos los usuarios y cambiar `role`, `is_active` o `location_id` es solo de administradores.
- Aprobar una cuenta pendiente es activarla (`PUT` con `is_active: true`); rechazarla es borrarla
  (`DELETE`). Las dos avisan por correo a quien se registró (D5 y D5b).
- Un admin no puede desactivarse, quitarse el rol de admin ni borrar su cuenta: así siempre queda alguien
  que administre (D5).
- Permisos por país (PR 10): aprobar exige un local, una cuenta que no es de admin no se queda sin él, y
  solo un gerente puede tener `extra_countries`. Las reglas están en el servicio; aquí son un 422.

Los correos salen en segundo plano con `send_safely`, después de responder: un fallo del proveedor solo
se registra.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlmodel import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.email import EmailSender, get_email_sender, send_safely
from app.core.errors import ApiError
from app.core.logs import console_logger
from app.domains.auth.dependencies import ensure_self_or_admin, forbidden, get_current_user, require_admin
from app.domains.locations.service import LocationsUnavailable, get_location
from app.domains.users import service
from app.domains.users.database import AuthStore
from app.domains.users.dependencies import get_auth_store
from app.domains.users.emails import build_approved_email, build_registration_email, build_rejected_email
from app.domains.users.exceptions import AccountRuleError, DuplicateEmailError
from app.domains.users.models import (
    USER_CREATED_MESSAGE,
    Role,
    User,
    UserCreate,
    UserCreated,
    UserListItem,
    UserPublic,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["users"])

UNAUTHORIZED = {401: {"description": "Falta el token o no es válido"}}
FORBIDDEN = {
    403: {
        "description": "No es tu cuenta y no eres admin, o un admin intenta desactivarse, quitarse el rol o "
        "borrarse (`forbidden`)"
    }
}
NOT_FOUND = {404: {"description": "No existe ningún usuario con ese ID (`user_not_found`)"}}
CONFLICT = {409: {"description": "Ya existe un usuario con ese email (`duplicate_email`)"}}
INVALID = {422: {"description": "Entrada inválida (`invalid_request`, con `details` por campo)"}}
ADMIN_ONLY_FIELDS = {"role", "is_active", "location_id", "extra_countries"}
SELF_LOCKOUT_MESSAGE = "No puedes desactivar tu cuenta, quitarte el rol de administrador ni borrarla."

logger = console_logger("api.users")


def duplicate_email(error: DuplicateEmailError) -> ApiError:
    return ApiError(409, "duplicate_email", f"Ya existe un usuario con el email {error.email}.")


def account_rule(error: AccountRuleError) -> ApiError:
    return ApiError(422, "invalid_request", error.message, details=[{"field": error.field, "message": error.message}])


def not_found(user_id: str) -> ApiError:
    return ApiError(404, "user_not_found", f"No existe ningún usuario con el ID {user_id}.")


def locks_out_admin(current: User, user_id: str, data: UserUpdate) -> bool:
    """Si un admin intenta desactivar su propia cuenta o quitarse el rol de admin."""
    if current.id != user_id or current.role != Role.ADMIN:
        return False
    fields = data.model_fields_set
    return ("is_active" in fields and data.is_active is False) or ("role" in fields and data.role != Role.ADMIN)


def profile_name(store: AuthStore, user_id: str) -> str | None:
    profile = store.profiles.get_by_user_id(user_id)
    return profile.name if profile else None


def location_label(session: Session, location_id: int | None) -> str | None:
    """Nombre del local para el correo de aprobación; si la base no responde, su número."""
    if location_id is None:
        return None
    try:
        location = get_location(session, location_id)
    except LocationsUnavailable as error:
        logger.warning(f"Correo de aprobación sin el nombre del local {location_id}: {error.reason}")
        location = None
    return location.name if location is not None else f"Local {location_id}"


@router.post("", response_model=UserCreated, status_code=status.HTTP_201_CREATED, responses={**CONFLICT, **INVALID})
def register_user(
    data: UserCreate,
    background_tasks: BackgroundTasks,
    store: AuthStore = Depends(get_auth_store),
    sender: EmailSender = Depends(get_email_sender),
    settings: Settings = Depends(get_settings),
) -> UserCreated:
    """Registra un usuario con rol `user` y crea su perfil con `name`, `phone` y `address` (opcionales).

    La cuenta queda inactiva y pendiente de aprobación: no puede iniciar sesión hasta que un admin la
    apruebe, y cada admin activo recibe un correo con el enlace a las cuentas pendientes.

    La contraseña se guarda hasheada con bcrypt; nunca en texto plano. La respuesta solo trae el `id`
    de la cuenta y una confirmación: ni el email ni el perfil que se acaban de enviar.
    """
    try:
        user, _profile = service.create_user(store, data, pending_approval=True)
    except DuplicateEmailError as error:
        raise duplicate_email(error) from None
    for admin in service.list_active_admins(store):
        message = build_registration_email(
            to=admin.email,
            admin_name=profile_name(store, admin.id),
            new_email=user.email,
            new_name=data.name,
            frontend_url=settings.frontend_url,
        )
        background_tasks.add_task(send_safely, sender, message)
    return UserCreated(id=user.id, message=USER_CREATED_MESSAGE)


@router.get(
    "",
    response_model=list[UserListItem],
    responses={**UNAUTHORIZED, 403: {"description": "Solo administradores (`forbidden`)"}},
)
def list_users(
    _admin: User = Depends(require_admin), store: AuthStore = Depends(get_auth_store)
) -> list[UserListItem]:
    """Lista todos los usuarios con el nombre de su perfil. Solo administradores: incluye los emails de
    todas las cuentas. Las pendientes de aprobación llevan `pending_approval: true` (PR 7b)."""
    return [
        UserListItem(**user.to_public().model_dump(), name=profile_name(store, user.id))
        for user in service.list_users(store)
    ]


@router.get("/{user_id}", response_model=UserPublic, responses={**UNAUTHORIZED, **FORBIDDEN, **NOT_FOUND})
def get_user(
    user_id: str, current: User = Depends(get_current_user), store: AuthStore = Depends(get_auth_store)
) -> UserPublic:
    """Datos de una cuenta: la propia o, si eres admin, cualquiera."""
    ensure_self_or_admin(current, user_id)
    user = service.get_user_by_id(store, user_id)
    if user is None:
        raise not_found(user_id)
    return user.to_public()


@router.put(
    "/{user_id}",
    response_model=UserPublic,
    responses={**UNAUTHORIZED, **FORBIDDEN, **NOT_FOUND, **CONFLICT, **INVALID},
)
def update_user(
    user_id: str,
    data: UserUpdate,
    background_tasks: BackgroundTasks,
    current: User = Depends(get_current_user),
    store: AuthStore = Depends(get_auth_store),
    sender: EmailSender = Depends(get_email_sender),
    settings: Settings = Depends(get_settings),
    session: Session = Depends(get_db),
) -> UserPublic:
    """Actualiza las credenciales enviadas (`email`, `password`). `role`, `is_active` y `location_id`
    (el local de la cuenta; null lo quita), solo un admin.

    Activar una cuenta pendiente (`is_active: true`) la aprueba, y quien se registró recibe un correo con
    su rol, su local y el enlace al login. Un admin no puede desactivarse ni quitarse el rol de admin.

    Permisos por país (PR 10): aprobar exige `location_id`, a una cuenta que no es de admin no se le puede
    quitar, y `extra_countries` (los países que un gerente ve además del suyo) solo vale para gerentes;
    si la cuenta deja de ser gerente, los pierde. Si no, 422."""
    ensure_self_or_admin(current, user_id)
    if ADMIN_ONLY_FIELDS & data.model_fields_set and current.role != Role.ADMIN:
        raise forbidden("Solo un administrador puede cambiar role, is_active, location_id o extra_countries.")
    if locks_out_admin(current, user_id, data):
        raise forbidden(SELF_LOCKOUT_MESSAGE)
    before = service.get_user_by_id(store, user_id)
    try:
        user = service.update_user(store, user_id, data)
    except DuplicateEmailError as error:
        raise duplicate_email(error) from None
    except AccountRuleError as error:
        raise account_rule(error) from None
    if user is None:
        raise not_found(user_id)
    if before is not None and before.pending_approval and not user.pending_approval:
        message = build_approved_email(
            to=user.email,
            name=profile_name(store, user.id),
            role=user.role,
            location=location_label(session, user.location_id),
            frontend_url=settings.frontend_url,
        )
        background_tasks.add_task(send_safely, sender, message)
    return user.to_public()


@router.delete("/{user_id}", response_model=UserPublic, responses={**UNAUTHORIZED, **FORBIDDEN, **NOT_FOUND})
def delete_user(
    user_id: str,
    background_tasks: BackgroundTasks,
    current: User = Depends(get_current_user),
    store: AuthStore = Depends(get_auth_store),
    sender: EmailSender = Depends(get_email_sender),
) -> UserPublic:
    """Elimina la cuenta (la propia o, si eres admin, cualquiera) junto con su perfil, y la devuelve.

    Borrar una cuenta pendiente es rechazarla: quien se registró recibe un correo que lo dice. Un admin
    no puede borrar su propia cuenta."""
    ensure_self_or_admin(current, user_id)
    if current.id == user_id and current.role == Role.ADMIN:
        raise forbidden(SELF_LOCKOUT_MESSAGE)
    # El nombre se lee antes de borrar: el perfil se va con la cuenta.
    name = profile_name(store, user_id)
    user = service.delete_user(store, user_id)
    if user is None:
        raise not_found(user_id)
    if user.pending_approval:
        background_tasks.add_task(send_safely, sender, build_rejected_email(to=user.email, name=name))
    return user.to_public()
