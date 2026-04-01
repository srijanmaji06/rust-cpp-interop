"""
legacysafe.pipeline — 10-phase orchestration pipeline.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from rust_cpp_interop.legacysafe import logger
from rust_cpp_interop.legacysafe.analyzer import analyze, format_report
from rust_cpp_interop.legacysafe.config_store import get_project_dir
from rust_cpp_interop.legacysafe.phases import get_phase_prompt
from rust_cpp_interop.legacysafe.session import LegacysafeSession

LIBSAFECXX_INCLUDE = r"C:\Users\Dell\Desktop\rust-cpp-interop\safe-cpp\libsafecxx\single-header"

def _read_file(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8", errors="replace")
    except Exception as exc:
        return f"(could not read file: {exc})"


def _collect_cpp_files(directory: Path) -> dict[str, str]:
    cpp: dict[str, str] = {}
    for pattern in ("*.cpp", "*.cxx", "*.cc", "*.h", "*.hpp"):
        for p in sorted(directory.rglob(pattern)):
            cpp[str(p.resolve())] = _read_file(p.resolve())
    return cpp


def _write_extracted_files(files: dict[str, str]) -> int:
    """Write AI-extracted files to disk. Returns count of files written."""
    count = 0
    for path, content in files.items():
        try:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            count += 1
        except Exception as e:
            logger.warn(f"Failed to write {path}: {e}")
    return count


def run_circle_loop(
    circle_path: str,
    cpp_files: list[str],
    cpp_files_content: dict[str, str],
    session: LegacysafeSession,
    max_retries: int,
) -> bool:
    """Attempt to compile with circle; ask the AI to fix errors if it fails.

    cpp_files_content is updated in-place after each successful AI fix so
    subsequent error-fix prompts always reflect the latest file state.
    """
    logger.phase_start(10)
    logger.info(
        f"Invoking circle compiler: {circle_path} {' '.join(cpp_files)}"
    )

    for attempt in range(1, max_retries + 1):
        logger.compile_attempt(attempt)

        cmd = [f"./{circle_path}", "-I", str(LIBSAFECXX_INCLUDE)] + cpp_files
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except FileNotFoundError:
            logger.err(
                f"circle compiler not found at '{circle_path}'.\n"
                "  Install the Circle compiler: https://www.circle-lang.org\n"
                "  Or specify the path with --circle-path."
            )
            return False

        if result.returncode == 0:
            logger.phase_done(10)
            logger.compile_success()
            return True

        errors = (result.stderr or "") + (result.stdout or "")
        error_lines = errors.count("\n") + 1
        logger.compile_fail(attempt, error_lines)

        if attempt == max_retries:
            logger.err(
                f"Giving up after {max_retries} compile attempts. "
                "Manual intervention required."
            )
            logger.err(f"Last compiler output:\n{errors[:2000]}")
            return False

        logger.info(f"Sending {error_lines} error lines to AI for fixing...")
        try:
            # Pass current file contents so the stateless AI has full context
            response = session.send_error_fix_prompt(errors, attempt, cpp_files_content)
            extracted = session.extract_files(response)
            if extracted:
                written = _write_extracted_files(extracted)
                cpp_files_content.update(extracted)   # keep cache in sync
                logger.info(f"AI returned {len(extracted)} files, wrote {written} to disk.")
        except Exception as e:
            logger.phase_error(str(e))
            return False

    return False


def run_pipeline(args: argparse.Namespace, rs_path: Path) -> int:
    logger.banner()
    logger.info(f"Rust source : {rs_path}")
    logger.info(f"AI model    : {args.model}")

    proj_dir = get_project_dir() or rs_path.parent
    logger.info(f"Project dir : {proj_dir}")
    print()

    cpp_files: dict[str, str] = _collect_cpp_files(proj_dir)
    if cpp_files:
        logger.info(f"C++ files found ({len(cpp_files)}):")
        for p in cpp_files:
            logger.info(f"  * {p}")
    else:
        logger.warn(
            f"No C++ files (.cpp/.h/.hpp) found in project directory: {proj_dir}\n"
            "  Tip: ensure files are placed near your rust source or specify cpp folder."
        )
    print()

    # ── Phase 1: pure-Python static analysis (no AI call needed) ────────────
    logger.phase_start(1)
    logger.info("Running static analysis on Rust source (no AI)...")

    try:
        deps = analyze(rs_path)
    except FileNotFoundError as e:
        logger.err(str(e))
        return 1

    dep_report = format_report(deps)
    logger.deps_report({
        "functions":  deps.functions,
        "structs":    deps.structs,
        "libs":       deps.libs,
        "headers":    deps.headers,
    })
    logger.phase_done(1)

    if args.dry_run:
        logger.info("--dry-run: stopping after Phase 1 (no AI session started).")
        return 0

    # ── Phases 2-9: stateless AI calls ───────────────────────────────────────
    # Collect C++ files ONCE here; update the in-memory cache after each phase
    # so subsequent phases always see the latest transformed content without
    # touching the filesystem again.
    with LegacysafeSession() as session:

        for phase_n in range(2, 10):
            logger.phase_start(phase_n)
            try:
                phase = get_phase_prompt(
                    phase_n,
                    str(rs_path),
                    cpp_files=cpp_files,   # pass the live cache
                )

                logger.info(f"Sending Phase {phase_n} prompt to AI...")
                response = session.send_phase_prompt(phase.prompt, phase_n=phase_n)

                if hasattr(args, "verbose") and args.verbose:
                    print(response)

                extracted = session.extract_files(response)
                if extracted:
                    written = _write_extracted_files(extracted)
                    # Update in-memory cache so the next phase gets fresh content
                    cpp_files.update(extracted)
                    logger.info(
                        f"Phase {phase_n}: AI modified {len(extracted)} file(s), "
                        f"wrote {written} to disk."
                    )
                else:
                    logger.info(
                        f"Phase {phase_n}: no changes needed — skipped."
                    )

                logger.phase_done(phase_n)

            except Exception as e:
                logger.phase_error(f"Phase {phase_n} failed: {e}")
                return 1

        cpp_for_compile = [p for p in cpp_files if p.endswith(".cpp")
                           or p.endswith(".cxx") or p.endswith(".cc")]
        if not cpp_for_compile:
            logger.warn(
                "No .cpp/.cxx/.cc files found to compile. "
                "Attempting to compile any .cpp in current directory (recursive)."
            )
            cpp_for_compile = [str(p) for p in Path(".").rglob("*.cpp")]

        if not cpp_for_compile:
            logger.err(
                "No C++ source files found to compile. "
                "Ensure the C++ files are in the project directory."
            )
            return 1

        success = run_circle_loop(
            circle_path=args.circle_path,
            cpp_files=cpp_for_compile,
            cpp_files_content=cpp_files,   # live cache for stateless error-fix
            session=session,
            max_retries=args.max_retries,
        )

        return 0 if success else 1
