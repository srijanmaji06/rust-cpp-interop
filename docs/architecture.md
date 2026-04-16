# Architecture

This document explains the internal design of `rci`: how the two stages are structured, how the modules interact, and the key data flows between them.

---

## Table of Contents

- [High-Level Overview](#high-level-overview)
- [Package Layout](#package-layout)
- [Stage 1 — `legacysafe`](#stage-1--legacysafe)
  - [Orchestration: `pipeline.py`](#orchestration-pipelinepy)
  - [Phase Prompts: `phases.py`](#phase-prompts-phasespy)
  - [Static Analyser: `analyzer.py`](#static-analyser-analyzerpy)
  - [AI Session: `session.py`](#ai-session-sessionpy)
  - [Phase 10 — Circle Compile Loop](#phase-10--circle-compile-loop)
- [Stage 2 — `auto_cxx_bridge`](#stage-2--auto_cxx_bridge)
  - [Parser: `parser.py`](#parser-parserpy)
  - [Generator: `generator.py`](#generator-generatorpy)
  - [Modifier: `modifier.py`](#modifier-modifierpy)
  - [Validator: `validator.py`](#validator-validatorpy)
- [Shared AI Client — `ai_agent`](#shared-ai-client--ai_agent)
- [CLI Entry Point — `rci.py`](#cli-entry-point--rcipy)
- [Data Flow Diagram](#data-flow-diagram)
- [Key Design Decisions](#key-design-decisions)

---

## High-Level Overview

```
rci <file.rs> <cpp_folder>
        │
        ├── Stage 1: legacysafe
        │       Reads C++ files → sends phase prompts to Gemini → writes
        │       modified Safe C++ files back to disk → Circle compile loop
        │
        └── Stage 2: auto_cxx_bridge
                Parses safe C++ header (libclang) → sends to Gemini →
                writes bridge .rs + shim .h/.cpp → cargo check loop
```

`rci` is implemented entirely in Python. It orchestrates two independent sub-packages (`legacysafe` and `auto_cxx_bridge`) through a shared Gemini AI client (`ai_agent`).

---

## Package Layout

```
src/rust_cpp_interop/
├── rci.py                  # CLI: parses args, calls Stage 1 then Stage 2
│
├── ai_agent/               # Shared Gemini HTTP client
│   ├── config.py           # .env loading, API key list builder
│   └── providers.py        # OpenAI-compat Gemini client with key rotation
│
├── legacysafe/             # Stage 1 — Safe C++ translation
│   ├── pipeline.py         # Top-level orchestrator (10 phases)
│   ├── phases.py           # Prompt factory for phases 1–9
│   ├── analyzer.py         # Rust FFI static analyser (Phase 1, no AI)
│   ├── session.py          # Multi-turn AI conversation + file extractor
│   ├── logger.py           # Rich-formatted terminal output
│   └── config_store.py     # JSON-backed project directory persistence
│
└── auto_cxx_bridge/        # Stage 2 — cxx bridge generation
    ├── parser.py           # libclang AST → JSON digest
    ├── generator.py        # Gemini prompt + response parser → 3 files
    ├── modifier.py         # Cargo.toml + build.rs writer/updater
    └── validator.py        # cargo check subprocess wrapper
```

---

## Stage 1 — `legacysafe`

### Orchestration: `pipeline.py`

`run_pipeline(args, rs_path)` is the entry point for Stage 1. It drives the following sequence:

1. **Collect C++ files** — recursively globs `*.cpp`, `*.cxx`, `*.cc`, `*.h`, `*.hpp` from the target directory and reads their content into memory.
2. **Phase 1 (no AI)** — runs static analysis via `analyzer.py` and sends the dependency report to Gemini for confirmation.
3. **Phases 2–9 (AI loop)** — for each phase, re-reads files from disk, builds the phase prompt, sends it to Gemini, extracts file blocks from the response, and writes them back to disk.
4. **Phase 10 (compile loop)** — calls `run_circle_loop()`, which invokes the Circle compiler and iterates AI-fix rounds on failure.

A critical design choice: **files are re-read from disk between phases** so that each phase prompt contains the current state of the code, not the original. This allows changes from earlier phases to be visible to later prompts.

### Phase Prompts: `phases.py`

Each of the 9 prompt-generating phases is a standalone function returning a `PhasePrompt` named tuple:

```python
class PhasePrompt(NamedTuple):
    number:   int
    name:     str
    sentinel: str   # e.g. "[PHASE_3_COMPLETE]"
    prompt:   str
```

All C++ file contents are **embedded directly into the prompt** as fenced code blocks. The AI is instructed to:
- Never search the filesystem.
- Return modified files as fenced code blocks where the first line is a comment containing the **exact absolute path**.
- Print the `[PHASE_N_COMPLETE]` sentinel when done.

This design makes the pipeline portable: the AI session never needs filesystem access of its own.

### Static Analyser: `analyzer.py`

Phase 1 begins with a **no-AI static analysis** of the Rust source file. `analyzer.py` scans for:

- `extern "C"` function declarations linked from C++.
- `#[link(name = "...")]` annotations identifying native libraries.
- `use` paths that suggest C++ headers.
- Struct definitions crossing the FFI boundary.

The output is a structured `DependencyReport` converted to a readable text block and embedded in the Phase 1 prompt, giving the AI a verified starting point for scoping.

### AI Session: `session.py`

`LegacysafeSession` manages the **multi-turn conversation** with Gemini across all 10 phases:

- Maintains a message history so context accumulates across phases.
- `send_phase_prompt(prompt, phase_n)` appends the prompt, calls the AI, and returns the raw text response.
- `extract_files(response)` scans the response for fenced code blocks whose first line is a `// <absolute-path>` comment, returning a `dict[str, str]` of `{path: content}`.
- `send_error_fix_prompt(errors, attempt)` is used during Phase 10 to ask the AI to fix Circle compiler errors.

### Phase 10 — Circle Compile Loop

After phases 1–9 complete, `run_circle_loop()` in `pipeline.py`:

1. Invokes `circle -I <libsafecxx-include>` on all `.cpp`/`.cxx`/`.cc` files.
2. If it succeeds → done.
3. If it fails → sends stderr to Gemini, receives corrected file blocks, writes them to disk, and retries.
4. Gives up after `--max-retries` attempts (default: 10).

---

## Stage 2 — `auto_cxx_bridge`

### Parser: `parser.py`

`ASTExtractor` uses `libclang` to parse a C++ header file and produces a JSON-serialisable **digest** containing:

- All class/struct definitions with their methods and field types.
- Free function declarations and their signatures.
- Type aliases and enums.

This digest is the source of truth passed to the generator instead of raw C++ text, reducing hallucination risk from the AI.

### Generator: `generator.py`

`BridgeGenerator` wraps Gemini with a carefully structured prompt that instructs it to produce **exactly three files**:

| File | Purpose |
|------|---------|
| `<module>_shim.h` | C++ header exposing `cxx`-compatible function signatures |
| `<module>_shim.cpp` | C++ shim that delegates to the original class |
| `<module>_bridge.rs` | Rust `#[cxx::bridge]` module declaring opaque types and extern functions |

The `_parse_code_blocks()` helper extracts these files from the model's markdown response by reading the first `// <filename>` comment line inside each fenced block.

`BridgeGenerator.fix()` re-uses the same conversation history, appending the compiler errors and asking for corrections — keeping the model's context intact across repair rounds.

### Modifier: `modifier.py`

`ProjectModifier` handles all writes into the Rust project tree:

- `ensure_cargo_toml()` — adds `cxx` to `[dependencies]` and `cxx-build` to `[build-dependencies]` if not already present.
- `write_or_update_build_rs()` — generates (or rewrites) `build.rs` to compile the C++ shim sources and include the correct header directories via `cxx_build::bridge()`.

### Validator: `validator.py`

`Validator.validate_project(path)` runs `cargo check` as a subprocess and returns `(success: bool, error_message: str)`. This result drives the retry loop in `rci.py`.

---

## Shared AI Client — `ai_agent`

Both stages share a single Gemini client package.

### `config.py`

On import, `config.py` walks up the directory tree from its location searching for a `.env` file. It loads it by parsing `KEY=VALUE` lines manually (no third-party `dotenv` dependency). `load_api_keys()` returns a list of up to 5 `GEMINI_API_KEY{n}` values.

### `providers.py`

`providers.py` exposes two functions used by both sub-packages:

```python
generate(prompt, system=None) -> str
generate_with_history(history, system=None) -> str
```

Internally it uses the `openai` SDK pointed at Google's OpenAI-compatible Gemini endpoint (`https://generativelanguage.googleapis.com/v1beta/openai/`). **Key rotation** is implemented as a retry wrapper: if a call raises a quota or server error, the next key in the list is tried before giving up.

---

## CLI Entry Point — `rci.py`

`rci.py` is the single entry point registered as `rci` in `pyproject.toml`. Its responsibilities are:

1. **Argument parsing** — builds an `argparse.ArgumentParser` with all options for both stages, plus skip flags.
2. **Input validation** — confirms the `.rs` file and C++ folder exist before any AI calls.
3. **Stage dispatch** — calls `_run_progressive()` then `_run_bridge()` unless skipped.
4. **Header auto-detection** — `_find_primary_header()` looks for a `.h`/`.hpp` whose stem matches the folder name, or the only header present, before requiring `--header`.

---

## Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│  rci.py                                                             │
│                                                                     │
│  parse args ──► validate inputs                                     │
│                      │                                              │
│          ┌───────────┘                                              │
│          ▼                                                           │
│  ┌───────────────────────────────────┐                              │
│  │  Stage 1: _run_progressive()      │                              │
│  │                                   │                              │
│  │  set_project_dir(cpp_folder) ─────►  config_store.py            │
│  │                                   │                              │
│  │  run_pipeline(args, rs_path) ─────►  pipeline.py                │
│  │                                   │    │                         │
│  │                                   │    ├─► analyzer.py          │
│  │                                   │    │     └─ dep_report       │
│  │                                   │    │                         │
│  │                                   │    ├─► phases.py            │
│  │                                   │    │     └─ PhasePrompt      │
│  │                                   │    │                         │
│  │                                   │    ├─► session.py  ─────────►  ai_agent/providers.py
│  │                                   │    │     ├─ send prompt       │    └─ Gemini API
│  │                                   │    │     └─ extract files     │
│  │                                   │    │                         │
│  │                                   │    └─► circle (subprocess)  │
│  └───────────────────────────────────┘                              │
│          │                                                           │
│          ▼                                                           │
│  ┌───────────────────────────────────┐                              │
│  │  Stage 2: _run_bridge()           │                              │
│  │                                   │                              │
│  │  ASTExtractor(header) ────────────►  parser.py (libclang)       │
│  │       └─ json_digest              │                              │
│  │                                   │                              │
│  │  BridgeGenerator.generate() ──────►  generator.py               │
│  │       └─ {.rs, .h, .cpp} files    │    └─► ai_agent/providers.py│
│  │                                   │                              │
│  │  ProjectModifier ─────────────────►  modifier.py                │
│  │       ├─ ensure_cargo_toml()      │                              │
│  │       └─ write_or_update_build_rs()                              │
│  │                                   │                              │
│  │  Validator.validate_project() ────►  validator.py (cargo check) │
│  │       └─ if fail → generator.fix()►  generator.py               │
│  └───────────────────────────────────┘                              │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Key Design Decisions

### Files embedded in prompts, not referenced by path
All C++ file content is embedded directly into each phase prompt. The AI is told not to look at the filesystem at all. This removes any dependency on the AI agent having access to a compatible shell or working directory, and makes each prompt self-contained and reproducible.

### Sentinel tokens for phase completion
Each phase prompt ends with a unique `[PHASE_N_COMPLETE]` token. The session manager checks for this sentinel to know the AI is done. Without this, streaming responses or multi-part replies could be misinterpreted as complete.

### Re-reading files from disk between phases
Between phases 2–9, `pipeline.py` re-reads the C++ files from disk rather than threading the AI's previous response forward. This ensures each phase works on the actual committed state of the files, catching any writes from the previous phase and preventing stale content from being re-sent.

### Key rotation without a third-party library
`providers.py` implements key rotation as a simple retry loop over a list of API keys. No extra dependency (e.g., `tenacity`) is needed — the logic is ten lines of Python.

### Single source of truth for config: `.env`
All runtime configuration (API keys, tool paths) lives in one `.env` file. `config.py` loads it with a pure-Python parser, walking up the directory tree to find it. This means the tool works correctly regardless of where it is installed or invoked from.
