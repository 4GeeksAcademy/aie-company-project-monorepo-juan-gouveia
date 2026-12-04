"""`uv run set-location <email> <local>`: asignar o quitar el local de una cuenta (PR 5, D7)."""

import pytest

from app.domains.users import service
from app.domains.users.models import Role, UserCreate
from app.domains.users.set_location import main, parse_location


@pytest.fixture
def ana(auth_store):
    user, _ = service.create_user(auth_store, UserCreate(email="ana@brasaland.com", password="clave-de-ana"), role=Role.MANAGER)
    return user


def stored(auth_store, user):
    return service.get_user_by_id(auth_store, user.id)


def test_assigns_a_location(auth_store, ana, capsys):
    assert main(["Ana@Brasaland.com", "3"], auth_store) == 0

    assert stored(auth_store, ana).location_id == 3
    assert "ana@brasaland.com (manager) ahora tiene el local 3." in capsys.readouterr().out


def test_removes_the_location_of_an_admin_and_keeps_role_and_password(auth_store):
    admin, _ = service.create_user(auth_store, UserCreate(email="jefa@brasaland.com", password="clave-de-jefa"), role=Role.ADMIN)
    main(["jefa@brasaland.com", "3"], auth_store)

    assert main(["jefa@brasaland.com", "ninguno"], auth_store) == 0

    user = stored(auth_store, admin)
    assert (user.location_id, user.role) == (None, Role.ADMIN)
    assert service.authenticate_user(auth_store, "jefa@brasaland.com", "clave-de-jefa") is not None


def test_an_active_account_that_is_not_admin_keeps_its_location(auth_store, ana, capsys):
    # PR 10: su país sale del local; quitarlo es un error y no cambia nada.
    main(["ana@brasaland.com", "3"], auth_store)

    assert main(["ana@brasaland.com", "ninguno"], auth_store) == 1

    assert "necesita un local" in capsys.readouterr().err
    assert stored(auth_store, ana).location_id == 3


def test_the_same_location_changes_nothing(auth_store, ana, capsys):
    main(["ana@brasaland.com", "3"], auth_store)
    capsys.readouterr()

    assert main(["ana@brasaland.com", "3"], auth_store) == 0
    assert "No se hizo ningún cambio" in capsys.readouterr().out


def test_unknown_email_is_an_error_without_changes(auth_store, ana, capsys):
    assert main(["otra@brasaland.com", "3"], auth_store) == 1

    assert "No existe ninguna cuenta" in capsys.readouterr().err
    assert stored(auth_store, ana).location_id is None


@pytest.mark.parametrize("args", [[], ["ana@brasaland.com"], ["no-es-email", "3"], ["ana@brasaland.com", "15"], ["ana@brasaland.com", "x"]])
def test_bad_arguments_are_an_error_without_changes(auth_store, ana, capsys, args):
    assert main(args, auth_store) == 1

    assert "Uso: uv run set-location" in capsys.readouterr().err
    assert stored(auth_store, ana).location_id is None


@pytest.mark.parametrize(("text", "expected"), [("1", 1), (" 14 ", 14), ("Ninguno", None)])
def test_parse_location(text, expected):
    assert parse_location(text) == expected


@pytest.mark.parametrize("text", ["0", "15", "-1", "3.5", ""])
def test_parse_location_rejects_anything_else(text):
    with pytest.raises(ValueError):
        parse_location(text)
