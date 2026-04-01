"""
legacysafe.phases — All 10 pipeline phase prompt templates.

Each function returns a PhasePrompt named tuple with:
  - number:   phase index
  - name:     human-readable name
  - sentinel: token AI must print to signal completion
  - prompt:   the full text to send to ai_agent

Every prompt instructs the AI to print a sentinel token when done,
so the orchestrator knows exactly when to advance to the next phase.

Sentinel convention:  [PHASE_N_COMPLETE]

Key design: file contents are EMBEDDED directly in each prompt so that
ai_agent never needs to search the filesystem from its own cwd
(ai_agent/).  Absolute paths are stated explicitly so the AI
can write files back to the correct location using its Write tool.

NOTE: Code examples inside prompts use {{ / }} to escape literal braces
      inside Python f-strings.
"""
from __future__ import annotations
from typing import NamedTuple


class PhasePrompt(NamedTuple):
    number:   int
    name:     str
    sentinel: str   # token AI must print to signal completion
    prompt:   str


def _sentinel(n: int) -> str:
    return f"[PHASE_{n}_COMPLETE]"


def _format_file_block(path: str, content: str) -> str:
    """Format a file as a labelled fenced block for embedding in a prompt."""
    return (
        f"=== FILE: {path} ===\n"
        f"```cpp\n{content}\n```\n"
        f"=== END: {path} ===\n"
    )


def _brevity_preamble() -> str:
    """
    Return a preamble that instructs the AI to return files as code blocks.
    If no changes are needed for this phase, the AI must print ONLY the sentinel.
    """
    return (
        "## Output Rules (STRICT)\n"
        "- SKIP CONDITION: If NONE of the rules in this phase require any changes "
        "to the files provided above, print ONLY the sentinel token on its own line "
        "and NO code blocks whatsoever.\n"
        "- Return each MODIFIED file as a fenced markdown code block.\n"
        "- The FIRST LINE inside each code block MUST be a comment with the EXACT absolute file path.\n"
        "  Example: // C:/path/to/file.cpp\n"
        "- Do NOT write ANY comments in the generated code (except the path line).\n"
        "- Do NOT explain your reasoning, list changes, or describe what you would do.\n"
        "- After all file blocks, print the sentinel token on its own line.\n\n"
    )


def _write_tool_warning(sentinel: str) -> str:
    """
    Return a standard footer reminding the AI to output all files before the sentinel.
    """
    return (
        f"\nAfter returning ALL modified files as code blocks, print exactly:\n{sentinel}\n"
    )


def _format_rs_block(path: str, content: str) -> str:
    return (
        f"=== FILE: {path} ===\n"
        f"```rust\n{content}\n```\n"
        f"=== END: {path} ===\n"
    )


def _cpp_context(cpp_files: dict[str, str]) -> str:
    """Return an embedded block of all C++ target files with their absolute paths."""
    if not cpp_files:
        return "(No C++ files were found in the project directory.)\n"
    lines = [
        "The following C++ files are IN SCOPE for modification. Their full absolute paths\n"
        "are shown — use these EXACT paths as the first-line comment in your output code blocks.\n\n"
    ]
    for path, content in cpp_files.items():
        lines.append(_format_file_block(path, content))
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1 — Dependency & Target Identification
# ─────────────────────────────────────────────────────────────────────────────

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
        "## Rust Source File\n\n"
        f"{rs_block}\n"
        "## Static Analysis Dependency Report\n\n"
        "A static analysis has already been performed. Here is the dependency report\n"
        "identifying the C++ functions, structs, linked libraries, and headers that\n"
        "Rust calls into:\n\n"
        f"{dep_report}\n\n"
        "## C++ Files Found in Project Directory\n\n"
        f"{cpp_block}\n"
        "## Your Task for Phase 1\n\n"
        "1. Using the embedded Rust source and C++ files above (do NOT search the filesystem),\n"
        "   confirm the identified C++ targets by cross-referencing the content.\n"
        "2. Identify any ADDITIONAL C++ dependencies the static analysis may have missed\n"
        "   (e.g., indirect calls, macro-generated FFI, build.rs artifacts).\n"
        "3. State which of the embedded C++ files are IN SCOPE for Safe C++ conversion.\n"
        "   Use the absolute paths shown in the file headers.\n"
        "4. Produce a final scoping summary.\n\n"
        "IMPORTANT: All relevant file content has been provided above.\n"
        "Do NOT add any comments to any files.\n\n"
        f"When you are done, print exactly this token on its own line:\n{sentinel}\n"
    )
    return PhasePrompt(number=n, name="Dependency & Target Identification",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2 — File Preparation & Context Activation
# ─────────────────────────────────────────────────────────────────────────────

def phase_2_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 2
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 2: File Preparation & Context Activation\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (provided — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 2 Rules\n\n"
        "Apply the following Safe C++ pipeline rules to the target C++ files listed above.\n"
        "Return each modified file as a code block with the EXACT absolute path as the first comment line.\n\n"
        "a) Add the Safe C++ feature flag as the very FIRST line of every converted C++ file:\n"
        "       #feature on safety\n\n"
        "b) Add the Safe C++ standard library include:\n"
        "       #include <std2.h>\n"
        "   Remove or replace any conflicting legacy STL includes.\n\n"
        "c) Add a `safe` qualifier to functions that will be converted (preliminary pass):\n"
        "       int add(int a, int b) safe {{ return a + b; }}\n\n"
        "d) Do NOT yet fix any banned constructs or change logic - headers and context only.\n\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="File Preparation & Context Activation",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 3 — Eradicating Banned Constructs
# ─────────────────────────────────────────────────────────────────────────────

def phase_3_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 3
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 3: Eradicating Banned Constructs\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 3 Rules (Banned Constructs)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using the\n"
        "EXACT absolute paths shown above.\n\n"
        "a) RAW POINTERS: Replace ownership raw pointers T* with Safe C++ ownership types.\n"
        "   Use std2::box<T> for unique ownership, std2::rc<T> for shared ownership.\n"
        "   Truly unsafe raw pointer arithmetic must be in unsafe {} blocks with comments.\n\n"
        "b) NEW / DELETE: Replace every `new T(...)` with std2::make_box<T>(...).\n"
        "   Remove all bare new[] / delete[] - use std2::vector<T> or std2::array<T, N>.\n\n"
        "c) MALLOC / FREE / REALLOC: Replace with Safe C++ allocators or std2 containers.\n"
        "   If needed for interop, wrap in unsafe {} with a safety comment.\n\n"
        "d) NULL pointer checks: Replace with std2::optional<T> .has_value() checks.\n\n"
        "e) UNIONS: Replace union with std2::variant<T1, T2, ...> where appropriate.\n\n"
        "f) C-STYLE CASTS: Replace (T)x with static_cast<T>(x) or std2::bit_cast<T>(x).\n\n"
        "g) VOLATILE: Remove volatile qualifiers - replace with std::atomic<T>.\n\n"
        f"When ALL banned constructs are eradicated, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Eradicating Banned Constructs",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 4 — Standard Library & Type Translation
# ─────────────────────────────────────────────────────────────────────────────

def phase_4_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 4
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 4: Standard Library & Type Translation\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 4 Rules (Std Library & Types)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using\n"
        "the EXACT absolute paths shown above.\n\n"
        "a) STRING TYPES:\n"
        "   std::string       -> std2::string\n"
        "   std::string_view  -> std2::string_view\n"
        "   Raw char* (owned) -> std2::string\n"
        "   const char* (borrowed) -> std2::string_view\n\n"
        "b) CONTAINER TYPES:\n"
        "   std::vector<T>    -> std2::vector<T>\n"
        "   std::array<T, N>  -> std2::array<T, N>\n"
        "   std::map<K, V>    -> std2::map<K, V>\n"
        "   std::set<T>       -> std2::set<T>\n"
        "   std::list<T>      -> std2::list<T>\n\n"
        "c) SMART POINTER TYPES:\n"
        "   std::unique_ptr<T> -> std2::box<T>\n"
        "   std::shared_ptr<T> -> std2::rc<T> (or std2::arc<T> for thread-safe)\n"
        "   std::weak_ptr<T>   -> std2::weak<T>\n"
        "   std::optional<T>   -> std2::optional<T>\n\n"
        "d) FUNCTION TYPES: Remove std::bind - replace with lambdas.\n\n"
        "e) INTEGER TYPES: Replace plain int/long with fixed-width types (int32_t, uint64_t).\n\n"
        "f) Update ALL includes: replace individual STL headers with #include <std2.h>.\n\n"
        f"When all type translations are complete, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Standard Library & Type Translation",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 5 — Memory, Ownership & Initialization
# ─────────────────────────────────────────────────────────────────────────────

def phase_5_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 5
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 5: Memory, Ownership & Initialization\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 5 Rules (Memory & Ownership)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using\n"
        "the EXACT absolute paths shown above.\n\n"
        "a) OWNERSHIP CLARITY: Every object must have a single clear owner.\n"
        "   Functions returning heap-allocated objects must return std2::box<T>.\n"
        "   Pass borrowed references using T^ (borrow) or const T^ (immutable borrow).\n\n"
        "b) DEFINITE INITIALIZATION: Every variable must be initialized before use.\n"
        "   Add initializers to all uninitialized local variables.\n"
        "   Use value initialization: T var{}; (not T var; which is uninitialized)\n"
        "   Struct fields without defaults must be initialized in the constructor.\n\n"
        "c) DESTRUCTOR CORRECTNESS: All resource-managing classes must follow Rule of Zero\n"
        "   or explicitly define copy/move constructors and assignment operators.\n"
        "   Add = delete for copy ops on uniquely-owned types.\n\n"
        "d) RAII PATTERNS: Replace all manual acquire/release pairs with RAII wrappers.\n"
        "   File handles -> std2::file or scope guards.\n"
        "   Locks -> std2::lock_guard / std2::unique_lock.\n\n"
        "e) DANGLING REFERENCES: Remove raw reference captures in lambdas where the\n"
        "   referenced object may be destroyed before the lambda runs.\n\n"
        f"When all ownership and initialization rules are applied, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Memory, Ownership & Initialization",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 6 — Control Flow, Mutation & Exhaustiveness
# ─────────────────────────────────────────────────────────────────────────────

def phase_6_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 6
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 6: Control Flow, Mutation & Exhaustiveness\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 6 Rules (Control Flow & Mutation)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using\n"
        "the EXACT absolute paths shown above.\n\n"
        "a) EXHAUSTIVE PATTERN MATCHING: Every switch on an enum MUST be exhaustive.\n"
        "   Add a default: branch that calls std2::unreachable() if all cases are covered.\n"
        "   Prefer std2::visit on std2::variant for type-safe exhaustive matching.\n"
        "   The Circle compiler WILL reject non-exhaustive matches on variant types.\n\n"
        "b) MUTATION CONTROL: Apply const-correctness strictly.\n"
        "   Non-mutated parameters must be const T^ or const T&.\n"
        "   Local variables that never change must be const.\n"
        "   Non-mutating member functions must be const.\n\n"
        "c) GOTO ELIMINATION: Remove all goto statements.\n"
        "   Replace cleanup gotos with RAII scope guards or std2::expected<T,E>.\n\n"
        "d) FALLTHROUGH: Remove all implicit switch fallthrough.\n"
        "   Every non-empty case must end with break, return, or [[fallthrough]].\n\n"
        "e) SIGNED/UNSIGNED MIXTURES: Fix all mixed signed/unsigned comparisons.\n\n"
        f"When complete, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Control Flow, Mutation & Exhaustiveness",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 7 — Lifetime Annotations
# ─────────────────────────────────────────────────────────────────────────────

def phase_7_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 7
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 7: Lifetime Annotations\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 7 Rules (Lifetimes)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using\n"
        "the EXACT absolute paths shown above.\n\n"
        "Safe C++ (Circle) uses borrow checking like Rust. Every borrow must be annotated\n"
        "with a lifetime when the compiler cannot infer it automatically.\n\n"
        "a) BORROW SYNTAX: Use T^ for mutable borrow, const T^ for immutable borrow.\n"
        "   Replace T& references at function boundaries with borrow syntax where needed.\n\n"
        "b) LIFETIME PARAMETERS: Functions taking and returning borrows need explicit\n"
        "   lifetime annotations when the relationship is ambiguous.\n"
        "   Example: auto^ get_first(std2::vector<int>^ v) safe -> int^;\n"
        "   The returned borrow's lifetime is tied to v.\n\n"
        "c) SELF-REFERENTIAL STRUCTURES: Identify structs holding references to own data.\n"
        "   These require careful lifetime annotation or restructuring.\n\n"
        "d) FUNCTION BOUNDARIES: Every function returning T^ must document which input\n"
        "   lifetime the returned borrow derives from.\n\n"
        "e) OBJECT LIFETIMES: No object may be used after its owning scope ends.\n"
        "   Convert such patterns to std2::rc<T> for extended lifetime.\n\n"
        f"When all lifetime annotations are in place, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Lifetime Annotations",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8 — Threading & Complex Data Structures
# ─────────────────────────────────────────────────────────────────────────────

def phase_8_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 8
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 8: Threading & Complex Data Structures\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 8 Rules (Threading & Complex Data)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using\n"
        "the EXACT absolute paths shown above.\n\n"
        "a) THREAD SAFETY:\n"
        "   Replace std::mutex + raw shared_ptr with std2::mutex<T> (value-owning mutex).\n"
        "   Replace std::shared_ptr<T> in multi-threaded context with std2::arc<T>.\n"
        "   Remove mutable members used solely for mutex + non-thread-safe caches;\n"
        "   replace with std2::mutex<T> interior mutability.\n\n"
        "b) THREAD LOCAL STORAGE: Mark thread-local state with thread_local.\n"
        "   Ensure TLS uses only Safe C++ types (no raw pointers in TLS).\n\n"
        "c) COMPLEX DATA STRUCTURES:\n"
        "   Linked lists with raw pointers -> std2::list<T>.\n"
        "   Trees with raw pointers -> std2::box<Node> for children ownership.\n"
        "   Graphs -> index-based adjacency (integer IDs in std2::vector) instead of\n"
        "   raw pointer node links.\n\n"
        "d) CIRCULAR REFERENCES: Break reference cycles using std2::weak<T>.\n\n"
        "e) ASYNC / FUTURES: Ensure every future is awaited before parent scope exits.\n"
        "   Replace fire-and-forget std::async with properly joined threads.\n\n"
        "f) SEND/SYNC: Types shared across threads containing rc<T> or raw pointers\n"
        "   must be wrapped in std2::arc<std2::mutex<T>>.\n\n"
        f"When threading and data structures are fixed, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Threading & Complex Data Structures",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 9 — Legacy Interop & Unsafe Boundaries
# ─────────────────────────────────────────────────────────────────────────────

def phase_9_prompt(
    rs_file: str,
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    n = 9
    sentinel = _sentinel(n)
    cpp_block = _cpp_context(cpp_files or {})

    prompt = (
        _brevity_preamble()
        + f"legacysafe PIPELINE - Phase 9: Legacy Interop & Unsafe Boundaries\n"
        + f"Rust source: {rs_file}\n\n"
        + "## Target C++ Files (current state — do NOT search filesystem)\n\n"
        + f"{cpp_block}\n"
        "## Step 9 Rules (Interop & Unsafe)\n\n"
        "Apply the following rules to ALL target C++ files. Write them back using\n"
        "the EXACT absolute paths shown above.\n\n"
        "a) FFI / EXTERN C BOUNDARIES: ABI-compatible functions:\n"
        "   - Keep extern C linkage.\n"
        "   - Mark the body unsafe if it deals with raw pointers from C callers.\n"
        "   - At the FFI boundary, immediately convert raw pointers to Safe C++ borrows\n"
        "     or owned types. NEVER propagate raw pointers beyond the boundary function.\n"
        '   - Example boundary pattern:\n'
        "     extern C void process(int* data, size_t len) unsafe {\n"
        "         auto span = std2::span<int>{data, len}; // checked, safe wrapper\n"
        "         process_safe(span);\n"
        "     }\n\n"
        "b) UNSAFE BLOCKS: All remaining unsafe{} blocks must have a doc comment:\n"
        "     // SAFETY: <reason this is safe despite unsafe operations>\n"
        "   No undocumented unsafe blocks allowed.\n\n"
        "c) C LIBRARY WRAPPERS:\n"
        "   memcpy  -> std2::copy or std2::span assignment\n"
        "   strlen  -> .size() on std2::string_view\n"
        "   printf  -> std2::print or std::format\n"
        "   Wrap irreplaceable C calls in a single documented unsafe{} helper.\n\n"
        "d) LEGACY HEADERS: Remove #include <cstring>, #include <cstdlib>, etc.\n"
        "   covered by #include <std2.h>. Document any remaining C headers.\n\n"
        "e) FINAL SAFETY AUDIT: Scan all files for remaining raw pointer arithmetic,\n"
        "   uninitialized variables, and undocumented unsafe blocks. Fix or document all.\n\n"
        f"When all interop boundaries are safe, print exactly:\n{sentinel}\n"
        + _write_tool_warning(sentinel)
    )
    return PhasePrompt(number=n, name="Legacy Interop & Unsafe Boundaries",
                       sentinel=sentinel, prompt=prompt)


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def get_phase_prompt(
    phase_number: int,
    rs_file: str,
    dep_report: str = "",
    rs_content: str = "",
    cpp_files: dict[str, str] | None = None,
) -> PhasePrompt:
    """Return the PhasePrompt for the given phase number (1–9).

    Args:
        phase_number: 1–9
        rs_file:      Absolute path to the Rust source file (for display).
        dep_report:   Static analysis report text (Phase 1 only).
        rs_content:   Content of the Rust source file (embedded in Phase 1).
        cpp_files:    Dict of {absolute_path: file_content} for C++ targets.
                      Content is embedded directly in the prompt so the AI
                      never needs to search the filesystem.
    """
    dispatch = {
        1: lambda: phase_1_prompt(rs_file, dep_report, rs_content, cpp_files),
        2: lambda: phase_2_prompt(rs_file, cpp_files),
        3: lambda: phase_3_prompt(rs_file, cpp_files),
        4: lambda: phase_4_prompt(rs_file, cpp_files),
        5: lambda: phase_5_prompt(rs_file, cpp_files),
        6: lambda: phase_6_prompt(rs_file, cpp_files),
        7: lambda: phase_7_prompt(rs_file, cpp_files),
        8: lambda: phase_8_prompt(rs_file, cpp_files),
        9: lambda: phase_9_prompt(rs_file, cpp_files),
    }
    if phase_number not in dispatch:
        raise ValueError(f"No prompt defined for phase {phase_number} (valid: 1-9)")
    return dispatch[phase_number]()
