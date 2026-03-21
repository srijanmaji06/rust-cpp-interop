"""
legacysafe.logger — Colored terminal logging helpers.
"""
from __future__ import annotations
import sys

# ── ANSI color codes ──────────────────────────────────────────────────────────
C = {
    "cyan":    "\033[36m",
    "green":   "\033[32m",
    "yellow":  "\033[33m",
    "red":     "\033[31m",
    "blue":    "\033[34m",
    "magenta": "\033[35m",
    "bold":    "\033[1m",
    "dim":     "\033[2m",
    "reset":   "\033[0m",
}

if sys.platform == "win32":
    import os
    os.system("")  # Enable ANSI on Windows CMD/PowerShell

PHASE_NAMES = {
    1:  "Dependency & Target Identification",
    2:  "File Preparation & Context Activation",
    3:  "Eradicating Banned Constructs",
    4:  "Standard Library & Type Translation",
    5:  "Memory, Ownership & Initialization",
    6:  "Control Flow, Mutation & Exhaustiveness",
    7:  "Lifetime Annotations",
    8:  "Threading & Complex Data Structures",
    9:  "Legacy Interop & Unsafe Boundaries",
    10: "Compilation & Exhaustiveness Verification",
}


def _c(text: str, *keys: str) -> str:
    return "".join(C[k] for k in keys) + str(text) + C["reset"]


def banner():
    """Print the legacysafe startup banner."""
    print(_c("-" * 60, "cyan"))
    print(_c("  legacysafe", "cyan", "bold") + _c(" -- Rust -> Safe C++ Progressive Translator", "dim"))
    print(_c("-" * 60, "cyan"))


def phase_start(n: int, name: str | None = None):
    """Log the start of a pipeline phase."""
    name = name or PHASE_NAMES.get(n, f"Phase {n}")
    print()
    print(_c(f"[legacysafe] ---- Phase {n}: {name} ----", "cyan", "bold"))


def phase_done(n: int):
    """Log phase completion."""
    name = PHASE_NAMES.get(n, f"Phase {n}")
    print(_c(f"[legacysafe] [OK] Phase {n} ({name}) -- complete", "green"))


def phase_error(msg: str):
    """Log a phase-level error."""
    print(_c(f"[legacysafe] ✗  {msg}", "red"), file=sys.stderr)


def info(msg: str):
    print(_c(f"[legacysafe] {msg}", "cyan"))


def ok(msg: str):
    print(_c(f"[legacysafe] {msg}", "green"))


def warn(msg: str):
    print(_c(f"[legacysafe] Warning: {msg}", "yellow"))


def err(msg: str):
    print(_c(f"[legacysafe] Error: {msg}", "red"), file=sys.stderr)


def compile_attempt(n: int):
    """Log a circle compiler attempt."""
    print(_c(f"[legacysafe] [*] Compile attempt #{n} via circle compiler...", "magenta"))


def compile_success():
    """Log final successful compilation."""
    print()
    print(_c("-" * 60, "green"))
    print(_c("  [OK]  Compilation SUCCESSFUL -- Safe C++ translation complete!", "green", "bold"))
    print(_c("-" * 60, "green"))


def compile_fail(attempt: int, error_lines: int):
    """Log a failed compilation attempt."""
    print(_c(f"[legacysafe] [FAIL] Compile attempt #{attempt} failed ({error_lines} error lines). "
             "Feeding errors back to AI...", "yellow"))


def deps_report(deps: dict):
    """Pretty-print the static analysis dependency report."""
    print(_c("\n[legacysafe] -- Static Analysis Report --", "blue", "bold"))
    for key, items in deps.items():
        if items:
            label = key.replace("_", " ").title()
            print(_c(f"  {label}:", "blue"))
            for item in items:
                print(_c(f"    • {item}", "dim"))
    if not any(deps.values()):
        print(_c("  (no explicit C++ FFI constructs detected)", "dim"))
