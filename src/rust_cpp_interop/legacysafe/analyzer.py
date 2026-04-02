"""
legacysafe.analyzer — Phase 1 static analysis (pure Python, no AI).

Scans a Rust source file and identifies:
  - extern C functions called via FFI
  - #[link(name="...")] attributes (C++ library names)
  - extern "C" / unsafe extern block declarations
  - Rust structs that wrap C/C++ types (repr(C))
  - #include-equivalent headers inferred from use paths / extern blocks
"""
from __future__ import annotations
import re
from pathlib import Path
from typing import NamedTuple


class Dependencies(NamedTuple):
    functions:  list[str]   # C/C++ function names called
    structs:    list[str]   # C/C++ struct/type names
    libs:       list[str]   # linked library names (from #[link(name="...")])
    headers:    list[str]   # inferred / explicit header names
    ffi_blocks: list[str]   # raw extern blocks (snippets)


# ── Regex patterns ────────────────────────────────────────────────────────────

# #[link(name = "foo")] or #[link(name="foo")]
_RE_LINK = re.compile(r'#\s*\[\s*link\s*\(\s*name\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)

# fn declarations inside extern blocks  e.g.  fn add_numbers(a: i32, b: i32) -> i32;
_RE_EXTERN_FN = re.compile(r'fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(', re.MULTILINE)

# extern "C" { ... } or extern { ... } block — capture entire block
_RE_EXTERN_BLOCK = re.compile(
    r'extern\s+(?:"[^"]*"\s*)?\{([^}]*)\}',
    re.MULTILINE | re.DOTALL,
)

# repr(C) structs  — struct name
_RE_REPR_C_STRUCT = re.compile(
    r'#\s*\[\s*repr\s*\(\s*C\s*\)\s*\]\s*(?:pub\s+)?struct\s+([A-Za-z_][A-Za-z0-9_]*)',
    re.MULTILINE,
)

# unsafe { ffi::SomeFunc(...) } or unsafe { SomeNS::func(...) }
_RE_UNSAFE_CALL = re.compile(
    r'unsafe\s*\{[^}]*?(?:ffi\s*::\s*)?([A-Za-z_][A-Za-z0-9_:]*)\s*\(',
    re.MULTILINE | re.DOTALL,
)

# use ... ::ffi or use ... ::bindings  (common FFI module patterns)
_RE_USE_FFI = re.compile(
    r'use\s+([\w:]+(?:ffi|bindings|sys|raw|c_api)\b[\w:]*)',
    re.MULTILINE,
)

# type aliases wrapping c_ types    e.g.  type CInt = libc::c_int;
_RE_C_TYPES = re.compile(
    r'(?:libc|std::os::raw)::(c_[a-z_]+)',
    re.MULTILINE,
)

# Header files referenced in comments, e.g.: // #include <foo.h>  or  // #include "foo.h"
# Uses two alternation groups to avoid mixed-quote issues in the character class
_RE_COMMENT_INCLUDE = re.compile(
    r'//.*?#include\s*(?:<([\w./]+\.h(?:pp|xx)?)>|"([\w./]+\.h(?:pp|xx)?)")',
    re.MULTILINE,
)


def analyze(rs_path: str | Path) -> Dependencies:
    """
    Statically analyze a Rust source file.
    Returns a Dependencies tuple describing all identified C/C++ targets.
    """
    path = Path(rs_path)
    if not path.exists():
        raise FileNotFoundError(f"Rust file not found: {rs_path}")

    source = path.read_text(encoding="utf-8", errors="replace")

    # ── Extract extern blocks ─────────────────────────────────────────────────
    extern_blocks = _RE_EXTERN_BLOCK.findall(source)
    ffi_snippets  = [blk.strip()[:200] for blk in extern_blocks]  # truncate for display

    # ── Functions inside extern blocks ────────────────────────────────────────
    functions: list[str] = []
    for block in extern_blocks:
        fns = _RE_EXTERN_FN.findall(block)
        functions.extend(fns)

    # Also pick up unsafe FFI calls in function bodies
    unsafe_calls = _RE_UNSAFE_CALL.findall(source)
    for call in unsafe_calls:
        # Strip module prefix (ffi::, sys::, etc.)
        name = call.split("::")[-1]
        if name and name not in functions and not name.startswith("std"):
            functions.append(name)

    functions = _dedupe(functions)

    # ── Linked libraries ──────────────────────────────────────────────────────
    libs = _dedupe(_RE_LINK.findall(source))

    # ── repr(C) structs ───────────────────────────────────────────────────────
    structs = _dedupe(_RE_REPR_C_STRUCT.findall(source))

    # ── Inferred headers ─────────────────────────────────────────────────────
    headers: list[str] = []

    # From explicit comment-style includes — flatten both capture groups
    for m in _RE_COMMENT_INCLUDE.finditer(source):
        h = m.group(1) or m.group(2)
        if h:
            headers.append(h)

    # Infer from lib names: libfoo → foo.h / foo.hpp
    for lib in libs:
        # Strip leading "lib" prefix if present
        base = lib[3:] if lib.startswith("lib") else lib
        inferred = f"{base}.h"
        if inferred not in headers:
            headers.append(inferred)

    # Infer from c_ types usage (needs libc headers)
    c_types = _RE_C_TYPES.findall(source)
    if c_types:
        if "stdint.h" not in headers:
            headers.append("stdint.h")
        if "stddef.h" not in headers:
            headers.append("stddef.h")

    headers = _dedupe(headers)

    return Dependencies(
        functions=functions,
        structs=structs,
        libs=libs,
        headers=headers,
        ffi_blocks=ffi_snippets,
    )


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for i in items:
        stripped = i.strip()
        if stripped and stripped not in seen:
            seen.add(stripped)
            result.append(stripped)
    return result


def format_report(deps: Dependencies) -> str:
    """Return a human-readable summary string of the dependency report."""
    lines = ["=== Static Analysis: C/C++ Dependency Report ==="]
    if deps.functions:
        lines.append(f"\nC/C++ Functions ({len(deps.functions)}):")
        for f in deps.functions:
            lines.append(f"  - {f}")
    if deps.structs:
        lines.append(f"\nC/C++ Structs / repr(C) types ({len(deps.structs)}):")
        for s in deps.structs:
            lines.append(f"  - {s}")
    if deps.libs:
        lines.append(f"\nLinked Libraries ({len(deps.libs)}):")
        for lib in deps.libs:
            lines.append(f"  - {lib}")
    if deps.headers:
        lines.append(f"\nInferred C/C++ Headers ({len(deps.headers)}):")
        for h in deps.headers:
            lines.append(f"  - {h}")
    if not any([deps.functions, deps.structs, deps.libs, deps.headers]):
        lines.append("\n(No explicit C/C++ FFI constructs detected in this file.)")
    return "\n".join(lines)
