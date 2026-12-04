"""Modelos Pydantic del usuario.

`User` guarda solo credenciales, estado, rol, local y fecha de alta. El nombre visible y los datos de
contacto viven en `Profile`. El hash de la contraseña nunca sale en una respuesta (`UserPublic`).

El local (`location_id`, PR 5, decisión D4; brecha B10 del plan de telemetría) va aquí, junto al rol,
porque es un permiso y no un dato de contacto: gerentes y usuarios solo registran órdenes del
inventario de su local, y sin local no registran ninguna. Lo asigna un admin.

El registro es abierto pero con aprobación (PR 7b, decisión D4): una cuenta registrada nace inactiva y
con `pending_approval`, y no puede iniciar sesión hasta que un admin la activa. Las cuentas guardadas
antes no tienen el campo y valen como aprobadas.

Permisos por país (PR 10): el país de una cuenta es el de su local, así que toda cuenta que no es de admin
necesita uno, y aprobar exige asignarlo. Un admin puede abrir a un gerente otros países
(`extra_countries`); a un `user`, nunca.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, model_validator

from app.core.countries import CountryCode
from app.core.security import BCRYPT_MAX_BYTES
from app.domains.profiles.models import ProfileFields


class Role(StrEnum):
    """Únicos roles válidos según el briefing."""

    ADMIN = "admin"
    MANAGER = "manager"
    USER = "user"


VALID_ROLES = [role.value for role in Role]
MIN_PASSWORD_LENGTH = 8

# Los 14 locales de Brasaland (catálogo `locations`). Es el mismo rango que el inventario.
MIN_LOCATION_ID = 1
MAX_LOCATION_ID = 14
LocationId = Annotated[int, Field(ge=MIN_LOCATION_ID, le=MAX_LOCATION_ID, strict=True)]
# Campos que pueden enviarse como null en PUT /users/{id}: null quita el local de la cuenta.
NULLABLE_UPDATE_FIELDS = {"location_id"}


def _unique_sorted(values: list[str]) -> list[str]:
    return sorted(set(values))


# Países que un admin abre a un gerente, además del de su local (PR 10): sin repetidos y en orden.
ExtraCountries = Annotated[list[CountryCode], AfterValidator(_unique_sorted)]


def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _check_password(value: str) -> str:
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.")
    if len(value.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise ValueError(
            f"La contraseña no puede superar {BCRYPT_MAX_BYTES} bytes "
            f"(unos {BCRYPT_MAX_BYTES} caracteres sin acentos)."
        )
    return value


# El email se compara sin distinguir mayúsculas: se guarda en minúsculas y sin espacios extremos.
Email = Annotated[EmailStr, BeforeValidator(_strip), AfterValidator(str.lower)]
# La contraseña no se recorta: los espacios forman parte de ella.
Password = Annotated[str, AfterValidator(_check_password)]


class UserCreate(ProfileFields):
    """Entrada de POST /users: credenciales y, opcionalmente, el perfil inicial.

    No acepta `role` ni `is_active`: los registros nuevos son `user` y esperan la aprobación de un admin,
    que elige el rol y el local al aprobar.
    """

    model_config = ConfigDict(extra="forbid")

    email: Email = Field(description="Email con el que inicia sesión")
    password: Password = Field(
        description=f"Contraseña de {MIN_PASSWORD_LENGTH} caracteres a {BCRYPT_MAX_BYTES} bytes"
    )


class UserUpdate(BaseModel):
    """Entrada de PUT /users/{id}: solo cambian los campos enviados.

    `role`, `is_active`, `location_id` y `extra_countries` solo los puede cambiar un admin; lo comprueba el
    router. Activar una cuenta pendiente (`is_active: true`) es aprobarla. Las reglas que dependen del estado
    final de la cuenta (local obligatorio, otros países solo para gerentes) las aplica el servicio.
    """

    model_config = ConfigDict(extra="forbid")

    email: Email | None = None
    password: Password | None = None
    role: Role | None = Field(default=None, description="Solo admin: " + ", ".join(VALID_ROLES))
    is_active: bool | None = Field(default=None, description="Solo admin")
    location_id: LocationId | None = Field(
        default=None, description="Solo admin: local de la cuenta (1–14); null para quitarlo (solo a un admin)"
    )
    extra_countries: ExtraCountries | None = Field(
        default=None, description='Solo admin, y solo para gerentes: países que ve además del de su local ("CO", "US"); [] los quita'
    )

    @model_validator(mode="after")
    def check_fields(self) -> "UserUpdate":
        if not self.model_fields_set:
            raise ValueError(
                "Envía al menos uno de estos campos: email, password, role, is_active, location_id, extra_countries."
            )
        nulls = sorted(
            name
            for name in self.model_fields_set - NULLABLE_UPDATE_FIELDS
            if getattr(self, name) is None
        )
        if nulls:
            raise ValueError(f"Estos campos no pueden ser null: {', '.join(nulls)}.")
        return self


class UserPublic(BaseModel):
    """Lo que la API devuelve de un usuario: nunca incluye el hash de la contraseña."""

    id: str = Field(description="UUID del usuario; otros módulos lo guardan como `user_uuid`")
    email: str
    is_active: bool
    role: Role
    location_id: int | None = Field(
        default=None, description="Local de la cuenta (1–14); null si no tiene. Solo registra órdenes de ese local"
    )
    pending_approval: bool = Field(
        default=False,
        description="La cuenta se registró y espera a que un admin la apruebe (activándola) o la rechace (borrándola)",
    )
    extra_countries: list[CountryCode] = Field(
        default_factory=list,
        description="Solo gerentes: países que el admin le abrió además del de su local (PR 10)",
    )
    created_at: datetime


class UserListItem(UserPublic):
    """Una cuenta en `GET /users` (solo admin): `UserPublic` con el nombre de su perfil.

    La pantalla `/cuentas` (PR 7b, D5) muestra el nombre de cada cuenta; sin él tendría que pedir el perfil
    de cada una por separado.
    """

    name: str | None = Field(default=None, description="Nombre del perfil; null si no lo tiene")


class User(UserPublic):
    """Usuario guardado en TinyDB. Solo lo usan el repositorio, los servicios y la autenticación."""

    hashed_password: str
    # Último cambio o restablecimiento de contraseña (AUTH-03), en segundos enteros. Los tokens de
    # acceso emitidos antes dejan de valer. None en las cuentas que nunca la han cambiado.
    password_changed_at: datetime | None = None

    def to_public(self) -> UserPublic:
        return UserPublic(**self.model_dump(exclude={"hashed_password", "password_changed_at"}))


# El texto lo decidió el desarrollador (PR 7b, D5b): sin inicio de sesión automático tras registrarse.
USER_CREATED_MESSAGE = "Tu cuenta está creada y pendiente de aprobación. Te avisaremos por correo."


class UserCreated(BaseModel):
    """Salida de POST /users (registro público): el identificador de la cuenta y una confirmación.

    No reenvía el email ni los datos de perfil que el cliente acaba de enviar, ni detalles internos
    de la cuenta (`role`, `is_active`, `created_at`). Ver docs/serialization-audit.md (4.1, U1).
    """

    id: str = Field(description="UUID de la cuenta creada")
    message: str = Field(description="Confirmación del registro")
