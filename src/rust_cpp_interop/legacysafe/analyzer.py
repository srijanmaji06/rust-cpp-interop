"""
legacysafe.analyzer — Phase 1 static analysis (pure Python, no AI).

Scans a Rust source file and identifies extern C/C++ dependencies.
"""
from __future__ import annotations
import re
from pathlib import Path
from typing import NamedTuple


class Dependencies(NamedTuple):
    functions:  list[str]
    structs:    list[str]
    libs:       list[str]
    headers:    list[str]
    ffi_blocks: list[str]


_RE_LINK = re.compile(r'#\s*\[\s*link\s*\(\s*name\s*=\s*["\']([^"\']+)["\']\'', re.MULTILINE)
_RE_EXTERN_FN = re.compile(r'fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(', re.MULTILINE)
_RE_EXTERN_BLOCK = re.compile(
    r'extern\s+(?:"[^"]*"\s*)?\{([^}]*)\}',
    re.MULTILINE | re.DOTALL,
)
_RE_REPR_C_STRUCT = re.compile(
    r'#\s*\[\s*repr\s*\(\s*C\s*\)\s*\]\s*(?:pub\s+)?struct\s+([A-Za-z_][A-Za-z0-9_]*)',
    re.MULTILINE,
)


def analyze(rs_path: str | Path) -> Dependencies:
    """Statically analyze a Rust source file."""
    path = Path(rs_path)
    if not path.exists():
        raise FileNotFoundError(f"Rust file not found: {rs_path}")
    source = path.read_text(encoding="utf-8", errors="replace")
    extern_blocks = _RE_EXTERN_BLOCK.findall(source)
    ffi_snippets  = [blk.strip()[:200] for blk in extern_blocks]
    functions: list[str] = []
    for block in extern_blocks:
        functions.extend(_RE_EXTERN_FN.findall(block))
    libs    = _RE_LINK.findall(source)
    structs = _RE_REPR_C_STRUCT.findall(source)
    return Dependencies(
        functions=list(dict.fromkeys(functions)),
        structs=list(dict.fromkeys(structs)),
        libs=list(dict.fromkeys(libs)),
        headers=[],
        ffi_blocks=ffi_snippets,
    )


def format_report(deps: Dependencies) -> str:
    lines = ["=== Static Analysis: C/C++ Dependency Report ==="]
    if deps.functions:
        lines.append(f"\nC/C++ Functions ({len(deps.functions)}):")
        for f in deps.functions:
            lines.append(f"  - {f}")
    if not any([deps.functions, deps.structs, deps.libs, deps.headers]):
        lines.append("\n(No explicit C/C++ FFI constructs detected in this file.)")
    return "\n".join(lines)
