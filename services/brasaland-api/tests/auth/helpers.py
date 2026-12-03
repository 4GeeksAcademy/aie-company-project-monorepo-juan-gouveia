"""Utilidades comunes de la batería unitaria de autenticación (no son fixtures)."""

import re
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import BackgroundTasks
from sqlmodel import Session

from app.core.config import Settings, get_settings
from app.core.email import DisabledEmailSender, EmailSender
from app.domains.auth import passwords
from app.domains.auth.models import PasswordReset
from app.domains.users.database import AuthStore
from app.domains.users.models import User
from tests.helpers import raises_api_error  # noqa: F401  (se reexporta: las pruebas de auth lo importan de aquí)

PASSWORD = "parrilla-segura"
NEW_PASSWORD = "brasa-nueva-2026"

_TOKEN_IN_LINK = re.compile(r"[?&]token=([^\s&\"<]+)")


@dataclass
class EmailDeps:
    """Lo que FastAPI inyecta en las rutas de usuarios que envían correos (PR 7b), para llamarlas sin HTTP.

    Las tareas en segundo plano no se ejecutan solas: `run_background` las ejecuta, como haría FastAPI
    después de responder. Sin argumentos, un emisor que no envía nada y sin base de locales: sirve a las
    pruebas que no miran los correos.
    """

    sender: EmailSender = field(default_factory=DisabledEmailSender)
    session: Session | None = None
    background_tasks: BackgroundTasks = field(default_factory=BackgroundTasks)

    def register(self) -> dict:
        return {"background_tasks": self.background_tasks, "sender": self.sender, "settings": get_settings()}

    def update(self) -> dict:
        return {**self.register(), "session": self.session}

    def delete(self) -> dict:
        return {"background_tasks": self.background_tasks, "sender": self.sender}

    def run_background(self) -> None:
        for task in self.background_tasks.tasks:
            task.func(*task.args, **task.kwargs)


def request_reset(store: AuthStore, user: User, settings: Settings, now: datetime) -> tuple[PasswordReset, str]:
    """Pide un enlace de restablecimiento como `forgot-password` y devuelve la fila y el token del enlace."""
    request = passwords.request_password_reset(store, user.email, settings, now=now)
    assert request is not None, "la solicitud debía crear un enlace"
    return request.reset, token_from_email(request.message.text)


def token_from_email(text: str) -> str:
    """Extrae el token del enlace del correo, como lo haría quien lo abre."""
    match = _TOKEN_IN_LINK.search(text)
    assert match, "el correo no contiene un enlace con token"
    return match.group(1)
