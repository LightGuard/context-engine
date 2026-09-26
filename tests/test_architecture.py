from __future__ import annotations

import ast
from pathlib import Path


SOURCE_ROOT = Path(__file__).parents[1] / "src" / "context_engine"

# Current architectural dependency policy. Dependencies may point toward the
# domain/core, but inner code must not depend on outer adapters.
ALLOWED_CONTEXT_DEPENDENCIES = {
    "domain": {"domain"},
    "persistence": {"domain", "persistence"},
    "config": set(),
    "cli": {"cli", "config", "domain", "persistence"},
    "observation": {"observation", "domain"},
    "investigation": {"investigation", "domain"},
    "context": {"context", "domain"},
    "affordances": {"affordances", "domain"},
}


def _module_name(path: Path) -> str:
    relative = path.relative_to(SOURCE_ROOT)
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(["context_engine", *parts])


def _context_layer(module_name: str) -> str | None:
    parts = module_name.split(".")
    if len(parts) < 2 or parts[0] != "context_engine":
        return None
    return parts[1]


def _resolve_relative_import(
    module_name: str,
    level: int,
    imported_module: str | None,
) -> str | None:
    package = module_name.split(".")[:-1]
    if level > len(package):
        return None
    base = package[: len(package) - level + 1]
    if imported_module:
        base.extend(imported_module.split("."))
    return ".".join(base)


def _imported_context_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module_name = _module_name(path)
    imports: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names if alias.name.startswith("context_engine."))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                resolved = _resolve_relative_import(
                    module_name, node.level, node.module
                )
                if resolved and resolved.startswith("context_engine"):
                    imports.append(resolved)
            elif node.module and node.module.startswith("context_engine"):
                imports.append(node.module)

    return imports


def test_context_engine_dependencies_point_inward() -> None:
    violations: list[str] = []

    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        module_name = _module_name(path)
        source_layer = _context_layer(module_name)
        if source_layer is None or source_layer not in ALLOWED_CONTEXT_DEPENDENCIES:
            continue

        allowed = ALLOWED_CONTEXT_DEPENDENCIES[source_layer]
        for imported in _imported_context_modules(path):
            target_layer = _context_layer(imported)
            if target_layer is not None and target_layer not in allowed:
                violations.append(
                    f"{_module_name(path)} -> {imported} "
                    f"(allowed targets: {sorted(allowed)})"
                )

    assert not violations, "Architectural dependency violations:\n" + "\n".join(
        f"  - {violation}" for violation in violations
    )


def test_domain_has_no_infrastructure_or_adapter_dependencies() -> None:
    domain_root = SOURCE_ROOT / "domain"

    violations = []
    for path in sorted(domain_root.rglob("*.py")):
        for imported in _imported_context_modules(path):
            if not imported.startswith("context_engine.domain"):
                violations.append(f"{_module_name(path)} -> {imported}")

    assert not violations, (
        "Domain code must remain independent of infrastructure and adapters:\n"
        + "\n".join(f"  - {violation}" for violation in violations)
    )


def test_source_has_no_unapproved_external_runtime_dependencies() -> None:
    # The MVP has no runtime dependencies beyond the Python standard library.
    # This catches accidental additions before they become architectural
    # coupling rather than waiting for packaging/lockfile review.
    approved_top_level = {
        "__future__",
        "argparse",
        "collections",
        "contextlib",
        "dataclasses",
        "datetime",
        "json",
        "os",
        "pathlib",
        "sqlite3",
        "tomllib",
        "types",
        "typing",
        "uuid",
    }

    violations: list[str] = []
    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            else:
                continue

            for name in names:
                if name != "context_engine" and name not in approved_top_level:
                    violations.append(f"{_module_name(path)} imports {name}")

    assert not violations, "Unapproved runtime dependencies:\n" + "\n".join(
        f"  - {violation}" for violation in violations
    )
