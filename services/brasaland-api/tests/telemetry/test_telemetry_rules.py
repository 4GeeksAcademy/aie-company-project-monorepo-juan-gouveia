"""Tipos, valores y mínimos de cada propiedad: el receptor aplica las reglas de `event-schemas.json`."""

import pytest

from app.domains.telemetry.catalog import TELEMETRY_CATALOG
from app.domains.telemetry.generate_catalog import SUPPORTED_KEYWORDS, resolve_rule
from app.domains.telemetry.schemas import TelemetryEvent
from app.domains.telemetry.service import check_properties, check_value, parse_batch
from tests.telemetry.helpers import PROPERTIES, make_event


def check(event_type: str, **changes) -> str | None:
    """El motivo del rechazo de un evento válido de `event_type` con `changes` en sus propiedades."""
    properties = {**PROPERTIES[event_type], **changes}
    return check_properties(TelemetryEvent.model_validate(make_event(event_type, properties=properties)))


def rule(event_type: str, name: str) -> dict:
    return TELEMETRY_CATALOG[event_type].rules[name]


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"quantity": "18.5"}, "properties.quantity: se esperaba number"),
        ({"quantity": True}, "properties.quantity: se esperaba number"),
        ({"order_id": 7824.5}, "properties.order_id: se esperaba integer"),
        ({"country": 1}, "properties.country: se esperaba string"),
        ({"country": "MX"}, "properties.country: fuera de los valores permitidos"),
        ({"unit": "KG"}, "properties.unit: fuera de los valores permitidos"),
        ({"order_id": 0}, "properties.order_id: menor que 1"),
        ({"quantity": 0}, "properties.quantity: debe ser mayor que 0"),
        ({"unit_cost": -1}, "properties.unit_cost: debe ser mayor que 0"),
        ({"location_id": 15}, "properties.location_id: mayor que 14"),
    ],
)
def test_an_inbound_order_with_a_wrong_type_or_value_is_rejected(changes, reason):
    assert check("inbound_order_created", **changes) == reason


def test_an_integer_written_with_a_decimal_point_is_still_an_integer():
    # JSON no distingue 7824 de 7824.0; JSON Schema los trata como el mismo entero.
    assert check("inbound_order_created", order_id=7824.0) is None


@pytest.mark.parametrize("reason", ["invalid_credentials", "inactive_user", "pending_approval", "network_error"])
def test_login_failed_accepts_each_reason_of_its_schema(reason):
    # `pending_approval` llega con la 2.1.0: el login de una cuenta que espera aprobación (403).
    assert check("login_failed", failure_reason=reason) is None


def test_login_failed_rejects_a_reason_outside_its_schema():
    assert check("login_failed", failure_reason="session_expired") == (
        "properties.failure_reason: fuera de los valores permitidos"
    )


def test_strings_are_checked_against_their_length_and_pattern():
    assert check("frontend_error_captured", error_name="E" * 61) == (
        "properties.error_name: más largo que 60 caracteres"
    )
    assert check("frontend_error_captured", error_fingerprint="E7F6C011776E8DB7") == (
        "properties.error_fingerprint: no cumple el formato"
    )
    assert check("page_viewed", route="inventario") == "properties.route: no cumple el formato"


def test_a_pattern_does_not_accept_a_trailing_line_break():
    # En Python, `$` también casaría antes de un salto de línea final; JSON Schema no lo admite.
    assert check("frontend_error_captured", error_fingerprint="e7f6c011776e8db7\n") == (
        "properties.error_fingerprint: no cumple el formato"
    )


def test_arrays_are_checked_item_by_item():
    fields = rule("order_validation_failed", "invalid_fields")

    assert check_value(["quantity", "unit"], fields, "f") is None
    assert check_value(["quantity", "Unit"], fields, "f") == "f[1]: no cumple el formato"
    assert check_value(["quantity", "quantity"], fields, "f") == "f[1]: repetido"
    assert check_value([f"campo_{chr(97 + n)}" for n in range(21)], fields, "f") == "f: más de 20 elementos"
    assert check_value([], rule("supplier_created", "categories"), "c") == "c: menos de 1 elementos"


def test_nested_objects_follow_their_own_allowlist_and_rules():
    by_rule = rule("incident_report_analyzed", "invalid_by_rule")

    assert check_value({"missing_location": 2}, by_rule, "r") is None
    assert check_value({"missing_location": -1}, by_rule, "r") == "r.missing_location: menor que 0"
    assert check_value({"email": 1}, by_rule, "r") == "r.email: fuera del allowlist"
    assert check_value({"bad key!": 1}, by_rule, "r") == "r.<clave no válida>: fuera del allowlist"


def test_the_reason_never_copies_the_value():
    secret = "ana.perez@example.com"
    reasons = [
        check("inbound_order_created", country=secret),
        check("inbound_order_created", quantity=secret),
        check("frontend_error_captured", error_fingerprint=secret),
        check("frontend_error_captured", message_sanitized=secret * 10),
    ]

    assert all(reason and secret not in reason for reason in reasons)


def test_a_batch_rejects_only_the_event_with_a_wrong_value():
    good, bad = make_event("inbound_order_created"), make_event("inbound_order_created")
    bad["properties"]["quantity"] = -3

    parsed = parse_batch([good, bad])

    assert [str(event.eventId) for event in parsed.valid] == [good["eventId"]]
    assert [rejection.describe() for rejection in parsed.rejections] == [
        "events[1] inbound_order_created: properties.quantity: debe ser mayor que 0"
    ]


def test_every_rule_of_the_catalog_uses_only_supported_keywords():
    def keywords(node: dict) -> set[str]:
        found = set(node)
        if "items" in node:
            found |= keywords(node["items"])
        for nested in node.get("properties", {}).values():
            found |= keywords(nested)
        return found

    for event_type, entry in TELEMETRY_CATALOG.items():
        assert set(entry.rules) == set(entry.allowed), event_type
        for name, property_rule in entry.rules.items():
            assert keywords(property_rule) <= SUPPORTED_KEYWORDS, (event_type, name)


def test_the_generator_fails_on_a_keyword_the_receiver_cannot_check():
    schemas = {"definitions": {"properties": {"code": {"type": "string", "description": "x"}}}}

    assert resolve_rule(schemas, {"$ref": "#/definitions/properties/code"}, "e.code") == {"type": "string"}
    assert resolve_rule(schemas, {"allOf": [{"$ref": "#/definitions/properties/code"}], "maxLength": 3}, "e.code") == {
        "type": "string",
        "maxLength": 3,
    }
    with pytest.raises(ValueError, match="multipleOf"):
        resolve_rule(schemas, {"type": "number", "multipleOf": 5}, "e.code")

