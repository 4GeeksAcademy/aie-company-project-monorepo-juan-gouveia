"""Genera `catalog.py` desde `docs/telemetry/event-schemas.json` (fuente única de verdad).

Uso: `uv run telemetry-catalog` (después de cambiar `event-schemas.json`).

Entran los 44 eventos, sea cual sea su emisor: el receptor guarda los del backoffice y, cuando exista,
los de la API. Para cada uno se copian la versión del esquema, las propiedades obligatorias, el
allowlist, las reglas de cada propiedad (tipo, `enum`, mínimos, máximos, patrón, longitud…, con los
`$ref` y los `allOf` ya resueltos) y las tres anotaciones de la tabla `telemetry_events` (`x-level`,
`x-value` y `x-message`; plan de telemetría, sección 14.2). Si una propiedad usa una palabra clave de
JSON Schema que el receptor no sabe comprobar, el generador falla en lugar de ignorarla. La prueba `tests/telemetry/test_telemetry_catalog.py` falla si el
archivo generado no coincide con el JSON, así que no puede quedar desactualizado sin que se note.

Es una herramienta de desarrollo: lee `docs/`, que no forma parte de la imagen de la API. La API en
ejecución solo importa el `catalog.py` ya generado.
"""

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[5]
SCHEMAS_PATH = REPO_ROOT / "docs" / "telemetry" / "event-schemas.json"
OUTPUT_PATH = Path(__file__).with_name("catalog.py")

HEADER = '''"""ARCHIVO GENERADO por `app/domains/telemetry/generate_catalog.py` desde `docs/telemetry/event-schemas.json`.

No lo edites a mano: cambia el esquema y ejecuta `uv run telemetry-catalog`.

Los 44 eventos del plan, con la versión de su esquema, sus propiedades obligatorias, su allowlist, las
reglas de cada propiedad y cómo se guardan en `telemetry_events`: `level`, la propiedad que se copia en
`value` (o `None`) y la plantilla de `message` (plan de telemetría, sección 14.2).
"""

from typing import Any, NamedTuple


class CatalogEntry(NamedTuple):
    version: str
    required: tuple[str, ...]
    allowed: tuple[str, ...]
    rules: dict[str, dict[str, Any]]
    level: str
    value: str | None
    message: str


TELEMETRY_CATALOG: dict[str, CatalogEntry] = {
'''


# Las palabras clave que `service.check_value` sabe comprobar. Las anotaciones se descartan: `format`
# solo aparece junto a un `pattern` que ya dice lo mismo.
SUPPORTED_KEYWORDS = {
    "type",
    "enum",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "minLength",
    "maxLength",
    "pattern",
    "items",
    "minItems",
    "maxItems",
    "uniqueItems",
    "properties",
    "required",
    "additionalProperties",
}
ANNOTATIONS = {"description", "examples", "format"}


def _follow_ref(schemas: dict[str, Any], ref: str) -> dict[str, Any]:
    node: Any = schemas
    for part in ref.removeprefix("#/").split("/"):
        node = node[part]
    return node


def resolve_rule(schemas: dict[str, Any], rule: dict[str, Any], where: str) -> dict[str, Any]:
    """Las reglas de una propiedad, sin `$ref`, `allOf` ni anotaciones; falla ante una palabra clave nueva."""
    resolved: dict[str, Any] = {}
    if "$ref" in rule:
        resolved |= resolve_rule(schemas, _follow_ref(schemas, rule["$ref"]), where)
    for part in rule.get("allOf", []):
        resolved |= resolve_rule(schemas, part, where)
    for keyword, value in rule.items():
        if keyword in {"$ref", "allOf"} or keyword in ANNOTATIONS:
            continue
        if keyword not in SUPPORTED_KEYWORDS:
            raise ValueError(f"{where}: el receptor no sabe comprobar la palabra clave {keyword!r}")
        if keyword == "items":
            value = resolve_rule(schemas, value, f"{where}[]")
        elif keyword == "properties":
            value = {name: resolve_rule(schemas, sub, f"{where}.{name}") for name, sub in value.items()}
        elif keyword in {"required", "enum"}:
            value = tuple(value)
        resolved[keyword] = value
    return resolved


def build_catalog(schemas: dict[str, Any]) -> dict[str, dict[str, Any]]:
    catalog = {}
    for event_type, event in schemas["definitions"]["events"].items():
        properties = event["properties"]["properties"]
        catalog[event_type] = {
            "version": event["properties"]["schemaVersion"]["const"],
            "required": tuple(properties["required"]),
            "allowed": tuple(properties["properties"]),
            "rules": {
                name: resolve_rule(schemas, rule, f"{event_type}.{name}")
                for name, rule in properties["properties"].items()
            },
            "level": event["x-level"],
            "value": event["x-value"],
            "message": event["x-message"],
        }
    return catalog


def _literal(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, tuple):
        inner = ", ".join(_literal(item) for item in value)
        return f"({inner},)" if len(value) == 1 else f"({inner})"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_literal(key)}: {_literal(item)}" for key, item in value.items()) + "}"
    # json.dumps produce un literal válido en Python para cadenas (con comillas dobles) y números.
    return json.dumps(value, ensure_ascii=False)


def _rules_literal(rules: dict[str, dict[str, Any]]) -> list[str]:
    """Las reglas de un evento, una propiedad por línea."""
    if not rules:
        return ["        rules={},"]
    lines = ["        rules={"]
    lines += [f"            {_literal(name)}: {_literal(rule)}," for name, rule in rules.items()]
    lines.append("        },")
    return lines


def render_catalog(catalog: dict[str, dict[str, Any]]) -> str:
    lines = [HEADER.rstrip("\n")]
    for event_type, entry in catalog.items():
        lines.append(f"    {_literal(event_type)}: CatalogEntry(")
        for field, value in entry.items():
            if field == "rules":
                lines += _rules_literal(value)
            else:
                lines.append(f"        {field}={_literal(value)},")
        lines.append("    ),")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> None:
    schemas = json.loads(SCHEMAS_PATH.read_text(encoding="utf-8"))
    catalog = build_catalog(schemas)
    OUTPUT_PATH.write_text(render_catalog(catalog), encoding="utf-8")
    print(f"{len(catalog)} eventos escritos en app/domains/telemetry/catalog.py")


if __name__ == "__main__":
    main()
