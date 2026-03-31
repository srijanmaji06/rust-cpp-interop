"""
legacysafe.phases — Pipeline phase prompt templates (phases 1-3 implemented).
"""
from __future__ import annotations
from typing import NamedTuple


class PhasePrompt(NamedTuple):
    number:   int
    name:     str
    sentinel: str
    prompt:   str


def _sentinel(n: int) -> str:
    return f"[PHASE_{n}_COMPLETE]"


def _format_file_block(path: str, content: str) -> str:
    return (
        f"=== FILE: {path} ===\n"
        f"```cpp\n{content}\n```\n"
        f"=== END: {path} ===\n"
    )


def _brevity_preamble() -> str:
    return (
        "## Output Rules (STRICT)\n"
        "- Return each MODIFIED file as a fenced markdown code block.\n"
        "- The FIRST LINE inside each code block MUST be a comment with the EXACT absolute file path.\n"
        "- Do NOT write ANY comments in the generated code (except the path line).\n"
        "- After all file blocks, print the sentinel token on its own line.\n\n"
    )


def _write_tool_warning(sentinel: str) -> str:
    return f"\nAfter returning ALL modified files as code blocks, print exactly:\n{sentinel}\n"


def _format_rs_block(path: str, content: str) -> str:
    return (
        f"=== FILE: {path} ===\n"
        f"```rust\n{content}\n```\n"
        f"=== END: {path} ===\n"
    )


def _cpp_context(cpp_files: dict[str, str]) -> str:
    if not cpp_files:
        return "(No C++ files were found in the project directory.)\n"
    lines = ["The following C++ files are IN SCOPE for modification.\n\n"]
    for path, content in cpp_files.items():
        lines.append(_format_file_block(path, content))
    return "\n".join(lines)


def phase_1_prompt(
    rs_file: str,
    dep_report: str,
    rs_content: str = "",
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 1
    sentinel = _sentinel(n)
    rs_block = _format_rs_block(rs_file, rs_content) if rs_content else f"(Rust source path: {rs_file})\n"
    cpp_block = _cpp_context(cpp_files or {})
    prompt = (
        "You are the legacysafe AI assistant. We are translating legacy C++ code into Safe C++\n"
        "(Circle compiler dialect).\n\n"
        f"## Rust Source File\n\n{rs_block}\n"
        f"## Static Analysis Dependency Report\n\n{dep_report}\n\n"
        f"## C++ Files Found in Project Directory\n\n{cpp_block}\n"
        "## Your Task for Phase 1\n\n"
        "1. Confirm the identified C++ targets.\n"
        "2. Identify any additional C++ dependencies the static analysis may have missed.\n"
        "3. State which files are IN SCOPE for Safe C++ conversion.\n"
        "4. Produce a final scoping summary.\n\n"
        f"When you are done, print exactly:\n{sentinel}\n"
    )
    return PhasePrompt(number=n, name="Dependency & Target Identification",
                       sentinel=sentinel, prompt=prompt)


def phase_2_prompt(rs_file: str, cpp_files: dict[str, str] | None = None) -> PhasePrompt:
    n = 2
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})
    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 2: File Preparation & Context Activation\n"
        + f"Rust source: {rs_file}\n\n"
        + f"## Target C++ Files\n\n{cpp_block}\n"
        "## Step 2 Rules\n\n"
        "a) Add `#feature on safety` as the very FIRST line of every converted file.\n"
        "b) Add `#include <std2.h>` and remove conflicting legacy STL includes.\n"
        "c) Add a `safe` qualifier to functions that will be converted.\n"
        "d) Do NOT yet fix any banned constructs or change logic.\n\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="File Preparation & Context Activation",
                       sentinel=sentinel, prompt=prompt)


def phase_3_prompt(rs_file: str, cpp_files: dict[str, str] | None = None) -> PhasePrompt:
    n = 3
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})
    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 3: Eradicating Banned Constructs\n"
        + f"Rust source: {rs_file}\n\n"
        + f"## Target C++ Files\n\n{cpp_block}\n"
        "## Step 3 Rules\n\n"
        "a) RAW POINTERS: Replace with std2::box<T> or std2::rc<T>.\n"
        "b) NEW / DELETE: Replace with std2::make_box<T>(...).\n"
        "c) MALLOC / FREE / REALLOC: Replace with Safe C++ allocators.\n"
        "d) NULL pointer checks: Replace with std2::optional<T>.\n"
        "e) UNIONS: Replace with std2::variant<T1, T2, ...>.\n"
        "f) C-STYLE CASTS: Replace with static_cast<T>(x).\n"
        "g) VOLATILE: Remove; replace with std::atomic<T>.\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Eradicating Banned Constructs",
                       sentinel=sentinel, prompt=prompt)


def get_phase_prompt(
    phase_number: int,
    rs_file: str,
    dep_report: str = "",
    rs_content: str = "",
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    dispatch = {
        1: lambda: phase_1_prompt(rs_file, dep_report, rs_content, cpp_files),
        2: lambda: phase_2_prompt(rs_file, cpp_files),
        3: lambda: phase_3_prompt(rs_file, cpp_files),
    }
    if phase_number not in dispatch:
        raise ValueError(f"No prompt defined for phase {phase_number} (valid: 1-3 implemented so far)")
    return dispatch[phase_number]()
