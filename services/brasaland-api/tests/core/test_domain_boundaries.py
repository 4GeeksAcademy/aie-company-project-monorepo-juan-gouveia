"""Dependencias entre los dominios que une el PR 6 (reglas 1, 2 y 4 de la propuesta, sección 2.5).

- `suppliers` no depende de `inventory` ni de `procurement`.
- `inventory` solo pide al directorio a través de `suppliers.service`.
- `procurement` solo usa otros dominios a través de su `service.py`.

Así no hay ciclos, ningún dominio importa los modelos de otro y solo `inventory` escribe en sus tablas.
Lee los `import` de cada archivo sin ejecutarlos.
"""

import ast
from pathlib import Path

import pytest

DOMAINS = Path(__file__).resolve().parents[2] / "app" / "domains"


def imported_modules(domain: str) -> set[str]:
    """Los módulos `app.domains.*` que importa cualquier archivo del dominio."""
    modules = set()
    for path in (DOMAINS / domain).glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app.domains."):
                modules.add(node.module)
            elif isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names if alias.name.startswith("app.domains."))
    return modules


def foreign(domain: str) -> set[str]:
    """Los módulos de otros dominios que importa `domain`."""
    return {module for module in imported_modules(domain) if module.split(".")[2] != domain}


def test_suppliers_does_not_depend_on_inventory_or_procurement():
    assert not {module for module in foreign("suppliers") if module.split(".")[2] in {"inventory", "procurement"}}


def test_inventory_uses_the_directory_only_through_its_service():
    assert {module for module in foreign("inventory") if module.startswith("app.domains.suppliers")} == {
        "app.domains.suppliers.service"
    }


@pytest.mark.parametrize("module", sorted(foreign("procurement")))
def test_procurement_uses_other_domains_only_through_their_service(module):
    assert module.endswith(".service")


def test_procurement_reads_inventory_and_suppliers():
    assert foreign("procurement") == {"app.domains.inventory.service", "app.domains.suppliers.service"}
