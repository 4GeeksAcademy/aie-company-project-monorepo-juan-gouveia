"""Correos del registro con aprobación (PR 7b, decisiones D4b y D5b del desarrollador).

- A cada admin activo, cuando alguien se registra: quién es y un enlace a las cuentas pendientes. Sin
  botones de aprobar o rechazar: esas acciones se hacen en `/cuentas`, con sesión.
- A quien se registró, cuando un admin lo aprueba (con su rol, su local y el enlace al login) o lo
  rechaza (con el texto que fijó el desarrollador).

Mismo formato que el correo de restablecimiento (`app/domains/auth/emails.py`): HTML con estilos en
línea, una columna de 600 px como máximo, y también texto plano. Todo lo que escribe el usuario (nombre,
email) se escapa en el HTML.
"""

from html import escape

from app.core.email import EmailMessage
from app.domains.users.models import Role

PENDING_ACCOUNTS_PATH = "/cuentas?estado=pendiente"
LOGIN_PATH = "/login"

REGISTRATION_SUBJECT = "Nueva cuenta pendiente de aprobación en Brasaland"
APPROVED_SUBJECT = "Tu cuenta de Brasaland está aprobada"
REJECTED_SUBJECT = "Tu solicitud de acceso a Brasaland"
# Texto del desarrollador (D5b).
REJECTED_TEXT = "Tu solicitud de acceso a Brasaland no fue aprobada, ponte en contacto con un administrador."

ROLE_LABELS = {Role.ADMIN: "Administrador", Role.MANAGER: "Gerente", Role.USER: "Usuario"}


def _greeting(name: str | None) -> str:
    return f"Hola, {name}:" if name else "Hola:"


def _render(subject: str, greeting: str, paragraphs: list[str], button: tuple[str, str] | None) -> str:
    """El HTML del correo. `paragraphs` ya va escapado; `button` es (texto, enlace) sin escapar."""
    body = "\n".join(f'<p style="margin:0 0 16px;">{paragraph}</p>' for paragraph in paragraphs)
    action = ""
    if button is not None:
        label, link = button
        safe_link = escape(link, quote=True)
        action = f"""<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 24px;">
<tr><td style="border-radius:6px;background-color:#b91c1c;">
<a href="{safe_link}" style="display:inline-block;padding:14px 28px;font-family:Arial,Helvetica,sans-serif;font-size:16px;font-weight:bold;color:#ffffff;text-decoration:none;border-radius:6px;">{escape(label)}</a>
</td></tr>
</table>
<p style="margin:0 0 8px;">Si el botón no funciona, copia esta dirección en tu navegador:</p>
<p style="margin:0;word-break:break-all;font-size:14px;"><a href="{safe_link}" style="color:#b91c1c;">{safe_link}</a></p>"""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(subject)}</title>
</head>
<body style="margin:0;padding:0;background-color:#f3f4f6;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f3f4f6;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background-color:#ffffff;border:1px solid #fecaca;border-radius:8px;">
<tr><td style="padding:24px;font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.5;color:#111827;">
<p style="margin:0 0 16px;font-size:20px;font-weight:bold;color:#b91c1c;">Brasaland</p>
<p style="margin:0 0 16px;">{escape(greeting)}</p>
{body}
{action}
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


def build_registration_email(
    to: str, admin_name: str | None, new_email: str, new_name: str | None, frontend_url: str
) -> EmailMessage:
    """Aviso a un admin: una cuenta nueva espera aprobación."""
    who = f"{new_name} ({new_email})" if new_name else new_email
    link = f"{frontend_url}{PENDING_ACCOUNTS_PATH}"
    greeting = _greeting(admin_name)
    text = (
        f"{greeting}\n\n"
        f"{who} creó una cuenta en el backoffice de Brasaland y espera tu aprobación.\n\n"
        "Revisa las cuentas pendientes para aprobarla, eligiendo su rol y su local, o rechazarla:\n"
        f"{link}\n\n"
        "Brasaland\n"
    )
    html = _render(
        REGISTRATION_SUBJECT,
        greeting,
        [
            f"<strong>{escape(who)}</strong> creó una cuenta en el backoffice de Brasaland y espera tu aprobación.",
            "Revisa las cuentas pendientes para aprobarla, eligiendo su rol y su local, o rechazarla.",
        ],
        ("Revisar cuentas pendientes", link),
    )
    return EmailMessage(to=to, subject=REGISTRATION_SUBJECT, html=html, text=text)


def build_approved_email(
    to: str, name: str | None, role: Role, location: str | None, frontend_url: str
) -> EmailMessage:
    """Aviso a quien se registró: su cuenta está aprobada, con el rol y el local que eligió el admin."""
    link = f"{frontend_url}{LOGIN_PATH}"
    greeting = _greeting(name)
    role_label = ROLE_LABELS[role]
    location_label = location or "sin local asignado"
    text = (
        f"{greeting}\n\n"
        "Un administrador aprobó tu cuenta del backoffice de Brasaland. Ya puedes iniciar sesión.\n\n"
        f"Rol: {role_label}\n"
        f"Local: {location_label}\n\n"
        f"Inicia sesión aquí:\n{link}\n\n"
        "Brasaland\n"
    )
    html = _render(
        APPROVED_SUBJECT,
        greeting,
        [
            "Un administrador aprobó tu cuenta del backoffice de Brasaland. Ya puedes iniciar sesión.",
            f"<strong>Rol:</strong> {escape(role_label)}<br><strong>Local:</strong> {escape(location_label)}",
        ],
        ("Iniciar sesión", link),
    )
    return EmailMessage(to=to, subject=APPROVED_SUBJECT, html=html, text=text)


def build_rejected_email(to: str, name: str | None) -> EmailMessage:
    """Aviso a quien se registró: un admin rechazó la solicitud y la cuenta se borró."""
    greeting = _greeting(name)
    text = f"{greeting}\n\n{REJECTED_TEXT}\n\nBrasaland\n"
    html = _render(REJECTED_SUBJECT, greeting, [escape(REJECTED_TEXT)], None)
    return EmailMessage(to=to, subject=REJECTED_SUBJECT, html=html, text=text)
