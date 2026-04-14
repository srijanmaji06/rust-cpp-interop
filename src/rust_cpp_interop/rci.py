"""
rci — Rust ↔ C++ Interop: unified pipeline.

Usage:
    rci <file.rs> <cpp_folder> [options]

This command runs **two stages** in sequence:

Stage 1 — Progressive Safe C++ translation (legacysafe):
    Analyses the Rust source file and progressively translates the C++ codebase
    in <cpp_folder> through a 10-phase AI pipeline.

Stage 2 — CXX bridge generation (auto_cxx_bridge):
    Parses the primary C++ header in <cpp_folder>, generates the rust cxx::bridge
    glue code, and injects it into the target Rust project.

Examples:
    rci engine.rs ./legacy_cpp
    rci engine.rs ./legacy_cpp --rust-project-dir ./my_rust_crate
    rci engine.rs ./legacy_cpp --header engine.h --skip-progressive
    rci engine.rs ./legacy_cpp --skip-bridge
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Ensure .env is loaded
import rust_cpp_interop.ai_agent.config


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _find_primary_header(cpp_folder: Path) -> Path | None:
    """
    Heuristically find the 'main' C++ header inside *cpp_folder*.

    Priority order:
      1. A .h/.hpp file whose stem matches the folder name.
      2. Any single .h/.hpp file (if only one exists).
      3. None — caller must fall back to --header flag.
    """
    headers = list(cpp_folder.glob("*.h")) + list(cpp_folder.glob("*.hpp"))
    if not headers:
        return None
    # Prefer one whose stem equals the folder's name
    folder_stem = cpp_folder.name.lower()
    for h in headers:
        if h.stem.lower() == folder_stem:
            return h
    # Single header → unambiguous
    if len(headers) == 1:
        return headers[0]
    return None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rci",
        description=(
            "rci — Unified Rust ↔ C++ Interop tool.\n\n"
            "Runs the progressive Safe C++ translation pipeline (stage 1)\n"
            "followed by the cxx::bridge generation pipeline (stage 2).\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    # ── Positional args ───────────────────────────────────────────────────────
    parser.add_argument(
        "rs_file",
        metavar="<file.rs>",
        help="Path to the Rust source file to translate.",
    )
    parser.add_argument(
        "cpp_folder",
        metavar="<cpp_folder>",
        help="Directory containing the legacy C++ codebase.",
    )

    # ── Skip flags ────────────────────────────────────────────────────────────
    parser.add_argument(
        "--skip-progressive",
        action="store_true",
        help="Skip Stage 1 (legacysafe progressive translation). "
             "Useful if you only need to regenerate the cxx bridge.",
    )
    parser.add_argument(
        "--skip-bridge",
        action="store_true",
        help="Skip Stage 2 (cxx bridge generation). "
             "Useful if you only need the Safe C++ translation.",
    )

    # ── Bridge-specific options ───────────────────────────────────────────────
    bridge = parser.add_argument_group("Stage 2 — Bridge options")
    bridge.add_argument(
        "--rust-project-dir",
        metavar="DIR",
        default=None,
        help=(
            "Root of the Rust project that will consume the generated bridge "
            "(must contain Cargo.toml). Defaults to the parent directory of "
            "<file.rs>."
        ),
    )
    bridge.add_argument(
        "--header",
        metavar="FILE",
        default=None,
        help=(
            "Primary C++ header to parse for bridge generation. "
            "If omitted, rci tries to auto-detect it from <cpp_folder>."
        ),
    )

    # ── Progressive-specific options (forwarded to legacysafe) ───────────────
    prog = parser.add_argument_group("Stage 1 — Progressive translation options")
    prog.add_argument(
        "--model", "-m",
        default="gemini-2.5-flash",
        metavar="MODEL",
        help="AI model to use for the translation pipeline (default: gemini-2.5-flash).",
    )
    prog.add_argument(
        "--circle-path",
        default=os.environ.get("CIRCLE_PATH", "circle"),
        metavar="PATH",
        help="Path to the circle Safe C++ compiler (default: 'circle' on PATH, or from .env CIRCLE_PATH).",
    )
    prog.add_argument(
        "--phase-timeout",
        type=int,
        default=600,
        metavar="SECONDS",
        help="Timeout per AI phase in seconds (default: 600).",
    )
    prog.add_argument(
        "--max-retries",
        type=int,
        default=10,
        metavar="N",
        help="Max circle compile+fix iterations per phase before giving up (default: 10).",
    )
    prog.add_argument(
        "--dry-run",
        action="store_true",
        help="Stage 1 only: run Phase 1 static analysis, then stop (no AI, no compiler).",
    )
    prog.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print AI agent stdout in real-time.",
    )

    return parser


# ─────────────────────────────────────────────────────────────────────────────
# Stage runners
# ─────────────────────────────────────────────────────────────────────────────

def _run_progressive(args: argparse.Namespace, rs_path: Path, cpp_folder: Path) -> int:
    """Run the legacysafe 10-phase pipeline (Stage 1)."""
    from rust_cpp_interop.legacysafe import logger
    from rust_cpp_interop.legacysafe.config_store import set_project_dir
    from rust_cpp_interop.legacysafe.pipeline import run_pipeline

    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║  Stage 1 — Progressive Safe C++ Translation (legacysafe) ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()

    # Temporarily set the project dir to cpp_folder so legacysafe finds C++ files
    try:
        set_project_dir(str(cpp_folder))
    except Exception as e:
        print(f"[rci] Warning: could not save project dir: {e}", file=sys.stderr)

    # Build a Namespace that mirrors what legacysafe's run_pipeline() expects
    import types
    prog_args = types.SimpleNamespace(
        model=args.model,
        circle_path=args.circle_path,
        agent_dir=str(Path(__file__).parent / "ai_agent"),
        phase_timeout=args.phase_timeout,
        max_retries=args.max_retries,
        dry_run=args.dry_run,
        verbose=args.verbose,
    )

    try:
        return run_pipeline(prog_args, rs_path)
    except KeyboardInterrupt:
        print()
        logger.warn("Stage 1 interrupted by user.")
        return 130


def _run_bridge(args: argparse.Namespace, cpp_folder: Path, rs_path: Path) -> int:
    """Run the auto_cxx_bridge link pipeline (Stage 2)."""
    import json
    import os as _os
    import click

    # Determine which header to parse
    if args.header:
        header_path = Path(args.header)
        if not header_path.is_file():
            print(f"[rci] Error: specified header not found: {header_path}", file=sys.stderr)
            return 1
    else:
        header_path = _find_primary_header(cpp_folder)
        if header_path is None:
            print(
                f"[rci] Error: could not auto-detect a primary .h/.hpp header in {cpp_folder}.\n"
                "       Use --header <file.h> to specify one explicitly.",
                file=sys.stderr,
            )
            return 1

    # Determine the Rust project dir
    if args.rust_project_dir:
        rust_project = Path(args.rust_project_dir).resolve()
    else:
        # Default: parent of the .rs file (same dir usually has Cargo.toml)
        rust_project = rs_path.parent.resolve()
        # Walk up to find Cargo.toml if not present immediately
        candidate = rust_project
        for _ in range(4):
            if (candidate / "Cargo.toml").exists():
                rust_project = candidate
                break
            candidate = candidate.parent

    if not rust_project.exists():
        print(f"[rci] Error: Rust project directory not found: {rust_project}", file=sys.stderr)
        return 1

    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║  Stage 2 — CXX Bridge Generation                         ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()
    print(f"[rci] Header       : {header_path}")
    print(f"[rci] Rust project : {rust_project}")
    print()

    from rust_cpp_interop.ai_agent.config import load_api_keys
    # Check API key
    if not load_api_keys() and not _os.environ.get("MOCK_GEMINI"):
        print("[rci] Error: No GEMINI_API_KEY found (checked GEMINI_API_KEY1..5 and GEMINI_API_KEY).", file=sys.stderr)
        return 1

    from rust_cpp_interop.auto_cxx_bridge.parser import ASTExtractor
    from rust_cpp_interop.auto_cxx_bridge.generator import BridgeGenerator
    from rust_cpp_interop.auto_cxx_bridge.validator import Validator
    from rust_cpp_interop.auto_cxx_bridge.modifier import ProjectModifier

    MAX_RETRIES = 3

    print(f"[*] Parsing {header_path} using libclang...")
    extractor = ASTExtractor(str(header_path))
    try:
        digest = extractor.extract()
    except Exception as e:
        print(f"[!] Parsing failed: {e}", file=sys.stderr)
        return 1

    json_digest = json.dumps(digest, indent=2)
    module_name = header_path.stem

    generator = BridgeGenerator()
    validator = Validator()
    modifier  = ProjectModifier(str(rust_project))

    print("[*] Updating Cargo.toml with cxx dependencies...")
    modifier.ensure_cargo_toml()

    print("[*] Requesting bridge generation from Gemini...")
    files = generator.generate(json_digest, module_name)

    success = False
    src_dir    = rust_project / "src"
    src_dir.mkdir(exist_ok=True)
    header_dir = header_path.parent.resolve()

    for attempt in range(1, MAX_RETRIES + 1):
        print(f"[*] Injecting generated files into project (attempt {attempt}/{MAX_RETRIES})...")

        rust_file    = next((f for f in files if f.endswith(".rs")),  None)
        cpp_shim_h   = next((f for f in files if f.endswith(".h")),   None)
        cpp_shim_cpp = next((f for f in files if f.endswith(".cpp")), None)

        if not rust_file or not cpp_shim_h or not cpp_shim_cpp:
            print(
                f"[!] Generation error: expected 3 files (.rs, .h, .cpp), got: {list(files.keys())}",
                file=sys.stderr,
            )
            return 1

        bridge_rs_path  = src_dir / rust_file
        bridge_rs_path.write_text(files[rust_file], encoding="utf-8")

        shim_h_path   = header_dir / cpp_shim_h
        shim_h_path.write_text(files[cpp_shim_h], encoding="utf-8")

        shim_cpp_path = header_dir / cpp_shim_cpp
        shim_cpp_path.write_text(files[cpp_shim_cpp], encoding="utf-8")

        target_cpp_path = header_path.with_suffix(".cpp")
        cpp_sources = [str(shim_cpp_path)]
        if target_cpp_path.exists():
            cpp_sources.append(str(target_cpp_path))

        bridge_rs_rel  = _os.path.relpath(str(bridge_rs_path), str(rust_project))
        cpp_srcs_rel   = [_os.path.relpath(p, str(rust_project)) for p in cpp_sources]
        include_dir_rel = _os.path.relpath(str(header_dir), str(rust_project))

        print("[*] Updating build.rs...")
        modifier.write_or_update_build_rs(bridge_rs_rel, cpp_srcs_rel, [include_dir_rel])

        print("[*] Validating with cargo check...")
        success, err_msg = validator.validate_project(str(rust_project))

        if success:
            print("[+] Project compiles successfully!")
            break
        else:
            print(f"[!] Compilation failed:\n{err_msg}")
            if attempt == MAX_RETRIES:
                print("[!] Reached max retries. Giving up.", file=sys.stderr)
                break

            print("[*] Asking Gemini to fix compilation errors...")
            files = generator.fix(json_digest, files, err_msg, module_name)

    if not success:
        return 1

    print()
    print("Success! Generated safe Rust bindings and injected them into the Rust project.")
    return 0


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    # ── Validate inputs ───────────────────────────────────────────────────────
    rs_path = Path(args.rs_file)
    if not rs_path.is_file():
        print(f"[rci] Error: Rust source file not found: {rs_path}", file=sys.stderr)
        sys.exit(1)
    rs_path = rs_path.resolve()

    cpp_folder = Path(args.cpp_folder)
    if not cpp_folder.is_dir():
        print(f"[rci] Error: C++ folder not found: {cpp_folder}", file=sys.stderr)
        sys.exit(1)
    cpp_folder = cpp_folder.resolve()

    if args.skip_progressive and args.skip_bridge:
        print("[rci] Error: --skip-progressive and --skip-bridge together do nothing.", file=sys.stderr)
        sys.exit(1)

    print()
    print("┌──────────────────────────────────────────────────────────┐")
    print("│  rci — Rust ↔ C++ Interop                                │")
    print("└──────────────────────────────────────────────────────────┘")
    print(f"  Rust file  : {rs_path}")
    print(f"  C++ folder : {cpp_folder}")
    print()

    # ── Stage 1: Progressive Safe C++ Translation ─────────────────────────────
    if not args.skip_progressive:
        code = _run_progressive(args, rs_path, cpp_folder)
        if code not in (0, 130):  # 130 = Ctrl-C
            print(f"\n[rci] Stage 1 failed (exit {code}). Aborting.", file=sys.stderr)
            sys.exit(code)
    else:
        print("[rci] Skipping Stage 1 (--skip-progressive).")

    # ── Stage 2: CXX Bridge Generation ──────────────────────────────────────
    if not args.skip_bridge:
        code = _run_bridge(args, cpp_folder, rs_path)
        if code != 0:
            print(f"\n[rci] Stage 2 failed (exit {code}).", file=sys.stderr)
            sys.exit(code)
    else:
        print("[rci] Skipping Stage 2 (--skip-bridge).")

    print()
    print("rci pipeline complete!")
    sys.exit(0)


if __name__ == "__main__":
    main()
