"""Registro con aprobación (PR 7b, decisiones D4, D4b, D5 y D5b del desarrollador).

- Una cuenta registrada nace inactiva y pendiente; no inicia sesión hasta que un admin la aprueba.
- Cada admin activo recibe un aviso con el enlace a las cuentas pendientes.
- Aprobar (`PUT` con `is_active: true`) y rechazar (`DELETE`) avisan por correo a quien se registró.
- Un admin no puede desactivarse, quitarse el rol de admin ni borrar su cuenta.
"""

from app.core.security import create_access_token
from app.domains.auth import passwords
from app.domains.auth.dependencies import get_current_user
from app.domains.auth.router import issue_login_token
from app.domains.auth.schemas import LoginRequest
from app.domains.users.emails import REJECTED_TEXT
from app.domains.users.models import Role, UserCreate, UserUpdate
from app.domains.users.router import delete_user, register_user, update_user
from tests.auth.helpers import PASSWORD, raises_api_error

PENDING_LINK = "http://localhost:3001/cuentas?estado=pendiente"


def register(store, deps, **fields):
    data = UserCreate(**{"email": "nueva@brasaland.com", "password": PASSWORD, **fields})
    created = register_user(data, store=store, **deps.register())
    deps.run_background()
    return created


def update(store, deps, user_id, current, **fields):
    updated = update_user(user_id, UserUpdate(**fields), current=current, store=store, **deps.update())
    deps.run_background()
    return updated


def delete(store, deps, user_id, current):
    deleted = delete_user(user_id, current=current, store=store, **deps.delete())
    deps.run_background()
    return deleted


# --- Registro y aviso a los admins ----------------------------------------------------------


def test_apr_f1_registration_notifies_every_active_admin_and_nobody_else(
    auth_store, email_deps, email_sender, user_factory, admin_user
):
    user_factory("otra-admin@brasaland.com", role=Role.ADMIN, name="Olga")
    user_factory("admin-baja@brasaland.com", role=Role.ADMIN, is_active=False)
    user_factory("gerente@brasaland.com", role=Role.MANAGER)

    register(auth_store, email_deps, name="Nora Ruiz")

    assert sorted(message.to for message in email_sender.sent) == ["admin@brasaland.com", "otra-admin@brasaland.com"]
    message = next(message for message in email_sender.sent if message.to == "otra-admin@brasaland.com")
    assert message.subject == "Nueva cuenta pendiente de aprobación en Brasaland"
    assert "Hola, Olga:" in message.text
    assert "Nora Ruiz (nueva@brasaland.com)" in message.text
    assert PENDING_LINK in message.text
    assert f'href="{PENDING_LINK}"' in message.html


def test_apr_f1_admin_email_has_no_one_click_actions(auth_store, email_deps, email_sender, admin_user):
    register(auth_store, email_deps)

    (message,) = email_sender.sent
    # D4b: sin enlaces para aprobar o rechazar desde el correo; solo el de la lista de pendientes.
    assert message.html.count("href=") == 2
    assert message.html.count(f'href="{PENDING_LINK}"') == 2


def test_apr_l1_name_typed_at_registration_is_escaped_in_the_html(auth_store, email_deps, email_sender, admin_user):
    register(auth_store, email_deps, name='<a href="https://malo.example">Pulsa</a>')

    (message,) = email_sender.sent
    assert '<a href="https://malo.example">' not in message.html
    assert "&lt;a href=&quot;https://malo.example&quot;&gt;" in message.html


def test_apr_l1_registration_without_admins_sends_nothing(auth_store, email_deps, email_sender):
    register(auth_store, email_deps)

    assert email_sender.sent == []


# --- Una cuenta pendiente no entra ----------------------------------------------------------


def test_apr_x1_pending_account_cannot_log_in(auth_store, pending_user):
    with raises_api_error(403, "pending_approval") as error:
        issue_login_token(auth_store, LoginRequest(email=pending_user.email, password=PASSWORD))
    assert error.value.message == "Tu cuenta está pendiente de aprobación."


def test_apr_x1_wrong_password_on_a_pending_account_is_still_invalid_credentials(auth_store, pending_user):
    # No revela que la cuenta existe y espera aprobación sin la contraseña correcta.
    with raises_api_error(401, "invalid_credentials"):
        issue_login_token(auth_store, LoginRequest(email=pending_user.email, password="otra-clave-1"))


def test_apr_x1_a_token_of_a_pending_account_is_rejected(auth_store, pending_user):
    with raises_api_error(403, "pending_approval"):
        get_current_user(token=create_access_token(pending_user.id), store=auth_store)


def test_apr_x1_pending_account_gets_no_reset_link(auth_store, auth_settings, pending_user):
    assert passwords.request_password_reset(auth_store, pending_user.email, auth_settings) is None


# --- Aprobar --------------------------------------------------------------------------------


def test_apr_f2_approving_activates_and_emails_role_location_and_login_link(
    auth_store, email_deps, email_sender, admin_user, pending_user
):
    approved = update(
        auth_store, email_deps, pending_user.id, admin_user, is_active=True, role=Role.MANAGER, location_id=3
    )

    assert (approved.is_active, approved.pending_approval, approved.role, approved.location_id) == (
        True,
        False,
        Role.MANAGER,
        3,
    )
    (message,) = email_sender.sent
    assert (message.to, message.subject) == ("nueva@brasaland.com", "Tu cuenta de Brasaland está aprobada")
    assert "Hola, Nora Ruiz:" in message.text
    assert "Rol: Gerente" in message.text
    assert "Local: Medellín Envigado" in message.text
    assert "http://localhost:3001/login" in message.text
    issue_login_token(auth_store, LoginRequest(email=pending_user.email, password=PASSWORD))


def test_apr_l2_approving_without_location_is_refused(auth_store, email_deps, email_sender, admin_user, pending_user):
    # PR 10: el país de la cuenta sale de su local, así que aprobar exige asignarlo.
    with raises_api_error(422, "invalid_request") as error:
        update(auth_store, email_deps, pending_user.id, admin_user, is_active=True)

    assert error.value.message == "Para aprobar una cuenta, asígnale un local."
    assert error.value.details == [{"field": "location_id", "message": "Para aprobar una cuenta, asígnale un local."}]
    assert auth_store.users.get(pending_user.id).pending_approval is True
    assert email_sender.sent == []


def test_apr_l2_editing_a_pending_account_without_activating_it_keeps_it_pending(
    auth_store, email_deps, email_sender, admin_user, pending_user
):
    updated = update(auth_store, email_deps, pending_user.id, admin_user, role=Role.MANAGER, location_id=3)

    assert (updated.is_active, updated.pending_approval) == (False, True)
    assert email_sender.sent == []


def test_apr_l2_reactivating_a_deactivated_account_sends_no_approval_email(
    auth_store, email_deps, email_sender, admin_user, inactive_user
):
    reactivated = update(auth_store, email_deps, inactive_user.id, admin_user, is_active=True, location_id=1)

    assert reactivated.is_active is True
    assert email_sender.sent == []


# --- Rechazar -------------------------------------------------------------------------------


def test_apr_f3_rejecting_deletes_the_account_and_emails_the_fixed_text(
    auth_store, email_deps, email_sender, admin_user, pending_user
):
    delete(auth_store, email_deps, pending_user.id, admin_user)

    assert auth_store.users.get(pending_user.id) is None
    assert auth_store.profiles.get_by_user_id(pending_user.id) is None
    (message,) = email_sender.sent
    assert message.to == "nueva@brasaland.com"
    # El nombre se leyó antes de borrar el perfil.
    assert "Hola, Nora Ruiz:" in message.text
    assert REJECTED_TEXT == (
        "Tu solicitud de acceso a Brasaland no fue aprobada, ponte en contacto con un administrador."
    )
    assert REJECTED_TEXT in message.text
    assert REJECTED_TEXT in message.html


def test_apr_l3_deleting_an_approved_account_sends_nothing(auth_store, email_deps, email_sender, admin_user, active_user):
    delete(auth_store, email_deps, active_user.id, admin_user)

    assert email_sender.sent == []


# --- El admin no se deja fuera --------------------------------------------------------------


def test_apr_x2_admin_cannot_deactivate_or_demote_themselves(auth_store, email_deps, admin_user):
    for fields in ({"is_active": False}, {"role": Role.MANAGER}, {"role": Role.USER, "email": "x@brasaland.com"}):
        with raises_api_error(403, "forbidden"):
            update(auth_store, email_deps, admin_user.id, admin_user, **fields)

    stored = auth_store.users.get(admin_user.id)
    assert (stored.is_active, stored.role, stored.email) == (True, Role.ADMIN, "admin@brasaland.com")


def test_apr_x2_admin_cannot_delete_their_own_account(auth_store, email_deps, admin_user):
    with raises_api_error(403, "forbidden"):
        delete(auth_store, email_deps, admin_user.id, admin_user)

    assert auth_store.users.get(admin_user.id) is not None


def test_apr_l4_admin_can_still_edit_their_own_credentials(auth_store, email_deps, admin_user):
    updated = update(auth_store, email_deps, admin_user.id, admin_user, email="jefa@brasaland.com", role=Role.ADMIN)

    assert (updated.email, updated.role) == ("jefa@brasaland.com", Role.ADMIN)


def test_apr_l4_admin_can_deactivate_and_delete_another_admin(auth_store, email_deps, admin_user, user_factory):
    other = user_factory("otra-admin@brasaland.com", role=Role.ADMIN)

    assert update(auth_store, email_deps, other.id, admin_user, is_active=False).is_active is False
    delete(auth_store, email_deps, other.id, admin_user)
    assert auth_store.users.get(other.id) is None
