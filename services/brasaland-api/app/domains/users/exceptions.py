"""Errores del dominio de usuarios. El router los traduce a respuestas HTTP."""


class DuplicateEmailError(Exception):
    """Ya existe un usuario con ese email (sin distinguir mayúsculas)."""

    def __init__(self, email: str):
        super().__init__(email)
        self.email = email


class AccountRuleError(Exception):
    """El cambio dejaría la cuenta en un estado no permitido (PR 10): `field` es el campo afectado."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message
