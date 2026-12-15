from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from . import BASE_DIR

MAX_READ_BYTES = 5 * 1024 * 1024
SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".mypy_cache", ".pytest_cache"}


def allowed_roots() -> list[Path]:
    raw = os.environ.get("MCP_ALLOWED_ROOTS", "").strip()
    candidates = raw.split(os.pathsep) if raw else [str(BASE_DIR)]
    roots = []
    for item in candidates:
        if item.strip():
            p = Path(item.strip()).resolve()
            if p.exists() and p.is_dir():
                roots.append(p)
    return roots


def resolve_allowed(raw_path: str, *, allow_missing: bool = False) -> Path:
    p = Path(raw_path).expanduser()
    if not p.is_absolute():
        raise ValueError("La ruta debe ser absoluta.")
    if allow_missing:
        parent = p.parent.resolve(strict=True)
        candidate = parent / p.name
        # Resolve an existing file or symlink before checking the allowlist;
        # otherwise write_text() could follow a symlink outside the roots.
        if candidate.exists() or candidate.is_symlink():
            candidate = candidate.resolve(strict=True)
    else:
        candidate = p.resolve(strict=True)

    roots = allowed_roots()
    for root in roots:
        try:
            candidate.relative_to(root)
            return candidate
        except ValueError:
            continue
    raise PermissionError(f"Ruta fuera de los directorios autorizados: {raw_path}")


def read_file(path: str) -> str:
    target = resolve_allowed(path)
    if not target.is_file():
        raise ValueError("La ruta no es un fichero regular.")
    size = target.stat().st_size
    if size > MAX_READ_BYTES:
        raise ValueError(f"Fichero demasiado grande ({size} bytes). Máximo: {MAX_READ_BYTES}.")
    return target.read_text(encoding="utf-8")


def read_multiple_files(paths: list[str]) -> str:
    results = []
    for item in paths:
        try:
            results.append(f"===== {item} =====\n{read_file(item)}")
        except Exception as exc:
            results.append(f"===== {item} =====\nERROR: {exc}")
    return "\n\n".join(results)


def write_file(path: str, content: str, overwrite: bool = False) -> str:
    target = resolve_allowed(path, allow_missing=True)
    if target.exists() and not overwrite:
        raise FileExistsError("El fichero ya existe. Usa edit_file o establece overwrite=true.")
    if target.exists() and not target.is_file():
        raise ValueError("El destino existe y no es un fichero regular.")
    target.write_text(content, encoding="utf-8")
    return f"Escritos {len(content.encode('utf-8'))} bytes en {target}"


def edit_file(path: str, old_text: str, new_text: str) -> str:
    target = resolve_allowed(path)
    if not target.is_file():
        raise ValueError("La ruta no es un fichero regular.")
    content = read_file(str(target))
    occurrences = content.count(old_text)
    if occurrences != 1:
        raise ValueError(f"Se esperaba una única coincidencia; encontradas: {occurrences}. No se modificó el fichero.")
    target.write_text(content.replace(old_text, new_text, 1), encoding="utf-8")
    return f"Fichero actualizado: {target}"


def list_directory(path: str) -> list[dict[str, str]]:
    target = resolve_allowed(path)
    if not target.is_dir():
        raise ValueError("La ruta no es un directorio.")
    rows = []
    for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        try:
            resolved = resolve_allowed(str(child))
        except (PermissionError, FileNotFoundError):
            continue
        rows.append({
            "name": child.name,
            "type": "directory" if resolved.is_dir() else "file",
            "path": str(resolved),
        })
    return rows


def directory_tree(path: str, max_depth: int = 3) -> str:
    if max_depth < 0 or max_depth > 8:
        raise ValueError("max_depth debe estar entre 0 y 8.")
    root = resolve_allowed(path)
    if not root.is_dir():
        raise ValueError("La ruta no es un directorio.")
    lines = [str(root)]

    def walk(current: Path, depth: int) -> None:
        if depth >= max_depth:
            return
        try:
            children = sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError:
            return
        for child in children:
            if child.name in SKIP_DIRS:
                continue
            try:
                resolved = resolve_allowed(str(child))
            except (PermissionError, FileNotFoundError):
                continue
            lines.append("  " * (depth + 1) + ("[D] " if resolved.is_dir() else "[F] ") + child.name)
            if resolved.is_dir():
                walk(resolved, depth + 1)

    walk(root, 0)
    return "\n".join(lines[:5000])


def search_files(path: str, query: str, search_content: bool = False, max_results: int = 50) -> list[dict[str, str]]:
    root = resolve_allowed(path)
    if not root.is_dir():
        raise ValueError("La ruta inicial no es un directorio.")
    if not query:
        raise ValueError("query no puede estar vacío.")
    max_results = max(1, min(max_results, 200))
    results = []
    q = query.casefold()
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            candidate = Path(current) / name
            try:
                target = resolve_allowed(str(candidate))
                if not target.is_file():
                    continue
                matched = q in name.casefold()
                match_type = "filename" if matched else ""
                if search_content and not matched and target.stat().st_size <= 1024 * 1024:
                    try:
                        text = target.read_text(encoding="utf-8")
                        if q in text.casefold():
                            matched, match_type = True, "content"
                    except (UnicodeDecodeError, OSError):
                        pass
                if matched:
                    results.append({"path": str(target), "match": match_type})
                    if len(results) >= max_results:
                        return results
            except (PermissionError, FileNotFoundError, OSError):
                continue
    return results


def get_file_info(path: str) -> dict[str, object]:
    target = resolve_allowed(path)
    stat = target.stat()
    return {
        "path": str(target),
        "name": target.name,
        "type": "directory" if target.is_dir() else "file",
        "size_bytes": stat.st_size,
        "modified_timestamp": stat.st_mtime,
        "permissions": oct(stat.st_mode & 0o777),
    }
