"""Capa de servicios de usuarios: las operaciones que piden el briefing y la autenticación.

Reglas que aplica:
- La contraseña se hashea aquí, antes de llegar al repositorio; el texto plano nunca se guarda.
- Crear un usuario crea su perfil en la misma operación, y borrarlo borra también su perfil y sus
  enlaces de restablecimiento de contraseña.
- El email es único (409 en el router).
- Cambiar la contraseña, por cualquier vía, cierra las sesiones anteriores (`password_changed_at`).
- Una cuenta registrada nace inactiva y pendiente de aprobación (PR 7b); activarla la aprueba.
- Permisos por país (PR 10): aprobar exige un local, una cuenta que no es de admin no puede quedarse sin
  él (su país sale del local), y solo un gerente puede ver otros países (`extra_countries`); si deja de
  serlo, los pierde.

Los permisos (quién puede cambiar qué) los comprueba el router: estas funciones solo aplican cambios.
"""

import uuid
from datetime import UTC, datetime

from app.core.security import hash_password, verify_password
from app.domains.profiles.models import Profile
from app.domains.users.database import AuthStore
from app.domains.users.exceptions import AccountRuleError, DuplicateEmailError
from app.domains.users.models import Role, User, UserCreate, UserUpdate


def normalize_email(email: str) -> str:
    """Misma normalización que el modelo: minúsculas y sin espacios extremos."""
    return email.strip().lower()


def create_user(
    store: AuthStore, data: UserCreate, role: Role = Role.USER, *, pending_approval: bool = False
) -> tuple[User, Profile]:
    """Registra un usuario con la contraseña hasheada y crea su perfil con los datos opcionales.

    Con `pending_approval` (el registro público, PR 7b) la cuenta nace inactiva hasta que un admin la
    apruebe. Sin él (el script de admins y las pruebas), nace activa.
    """
    # El hash es lento a propósito; se calcula fuera del bloqueo para no frenar otras peticiones.
    user = User(
        id=str(uuid.uuid4()),
        email=data.email,
        hashed_password=hash_password(data.password),
        is_active=not pending_approval,
        pending_approval=pending_approval,
        role=role,
        created_at=datetime.now(UTC),
    )
    with store.lock:
        if store.users.get_by_email(user.email) is not None:
            raise DuplicateEmailError(user.email)
        store.users.insert(user)
        try:
            profile = store.profiles.create_for_user(user.id, data)
        except Exception:
            # Sin perfil no hay usuario: se deshace la inserción.
            store.users.delete(user.id)
            raise
    return user, profile


def get_user_by_id(store: AuthStore, user_id: str) -> User | None:
    return store.users.get(user_id)


def get_user_by_email(store: AuthStore, email: str) -> User | None:
    return store.users.get_by_email(normalize_email(email))


def list_users(store: AuthStore) -> list[User]:
    return store.users.list()


def list_active_admins(store: AuthStore) -> list[User]:
    """Los admins que pueden actuar: activos y ya aprobados. Reciben el aviso de cada registro."""
    return [user for user in store.users.list() if user.role == Role.ADMIN and user.is_active]


APPROVAL_NEEDS_LOCATION = "Para aprobar una cuenta, asígnale un local."
LOCATION_REQUIRED = "Una cuenta que no es de admin necesita un local: su país sale de él."
EXTRA_COUNTRIES_ONLY_MANAGERS = "Solo un gerente puede ver otros países."
# Campos cuyo cambio obliga a revisar las reglas de país de la cuenta.
ACCOUNT_RULE_FIELDS = {"role", "is_active", "location_id", "extra_countries"}


def apply_account_rules(current: User, changes: dict) -> None:
    """Comprueba las reglas de país (PR 10) con el estado final de la cuenta y completa `changes`.

    Lanza `AccountRuleError` si el cambio no se permite. Solo mira los cambios de rol, estado, local y
    países: editar el email o la contraseña de una cuenta antigua sin local no se bloquea. El local solo se
    exige a una cuenta que queda activa: desactivar una cuenta sin local, o quitárselo a una desactivada,
    se permite (no puede entrar, y reactivarla volverá a pedirlo).
    """
    if not ACCOUNT_RULE_FIELDS & changes.keys():
        return
    role = Role(changes.get("role", current.role))
    location_id = changes.get("location_id", current.location_id)
    active = changes.get("is_active", current.is_active)
    if current.pending_approval and active and location_id is None:
        raise AccountRuleError("location_id", APPROVAL_NEEDS_LOCATION)
    if role != Role.ADMIN and active and location_id is None:
        raise AccountRuleError("location_id", LOCATION_REQUIRED)
    if role != Role.MANAGER:
        if changes.get("extra_countries"):
            raise AccountRuleError("extra_countries", EXTRA_COUNTRIES_ONLY_MANAGERS)
        if current.extra_countries:
            changes["extra_countries"] = []


def update_user(store: AuthStore, user_id: str, data: UserUpdate, now: datetime | None = None) -> User | None:
    """Aplica los campos enviados. None si no existe; `AccountRuleError` si rompe una regla de país.

    Activar la cuenta (`is_active: true`) la saca de la espera de aprobación (PR 7b).

    Si llega `password`, se guarda solo su hash y, como en el cambio y el restablecimiento de
    AUTH-03, se guarda `password_changed_at` (los tokens emitidos antes dejan de valer) y se anulan
    los enlaces de restablecimiento pendientes. Antes no se hacía (bug H-1 de AUTH-088).
    """
    changes = data.model_dump(mode="json", exclude_unset=True)
    if changes.get("is_active") is True:
        changes["pending_approval"] = False
    password_changed = "password" in changes
    if password_changed:
        changes["hashed_password"] = hash_password(changes.pop("password"))
        # En segundos enteros, como `iat`: un token emitido justo después del cambio sigue valiendo.
        now = (now or datetime.now(UTC)).replace(microsecond=0)
        changes["password_changed_at"] = now.isoformat()
    with store.lock:
        current = store.users.get(user_id)
        if current is None:
            return None
        apply_account_rules(current, changes)
        if "email" in changes:
            owner = store.users.get_by_email(changes["email"])
            if owner is not None and owner.id != user_id:
                raise DuplicateEmailError(changes["email"])
        updated = store.users.update(user_id, changes)
        if updated is not None and password_changed:
            store.password_resets.mark_all_used(user_id, now)
    return updated


def delete_user(store: AuthStore, user_id: str) -> User | None:
    """Elimina el usuario y su perfil vinculado. Devuelve el usuario eliminado, o None si no existía."""
    with store.lock:
        user = store.users.delete(user_id)
        if user is not None:
            store.profiles.delete_for_user(user_id)
            store.password_resets.delete_for_user(user_id)
    return user


def authenticate_user(store: AuthStore, email: str, password: str) -> User | None:
    """Usuario si el email existe y la contraseña coincide con su hash; si no, None.

    Si el email no existe también se ejecuta bcrypt (ver verify_password), para no revelarlo por tiempo.
    El estado `is_active` lo comprueba quien llama, porque responde con otro error.
    """
    user = get_user_by_email(store, email)
    if not verify_password(password, user.hashed_password if user else None):
        return None
    return user
