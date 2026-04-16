# Project Guide & Tutorial

This guide walks you through using `rci` end-to-end, from a simple demo run to a real-world integration scenario, with annotated example output at each step.

> **Before you start:** Complete the [Installation Guide](installation.md) first.

---

## Table of Contents

- [Concepts in 60 Seconds](#concepts-in-60-seconds)
- [Tutorial 1 — Running the Bundled Demo](#tutorial-1--running-the-bundled-demo)
  - [Step 1: Dry Run (Static Analysis Only)](#step-1-dry-run-static-analysis-only)
  - [Step 2: Stage 1 Only (Safe C++ Translation)](#step-2-stage-1-only-safe-c-translation)
  - [Step 3: Stage 2 Only (CXX Bridge Generation)](#step-3-stage-2-only-cxx-bridge-generation)
  - [Step 4: Full Pipeline](#step-4-full-pipeline)
- [Tutorial 2 — Integrating Your Own Codebase](#tutorial-2--integrating-your-own-codebase)
- [Reading the Terminal Output](#reading-the-terminal-output)
- [Common Scenarios & Flags](#common-scenarios--flags)
- [Troubleshooting](#troubleshooting)

---

## Concepts in 60 Seconds

`rci` runs two stages back-to-back:

| Stage | Tool | What it does |
|-------|------|-------------|
| 1 | `legacysafe` | Rewrites your C++ to Safe C++ through a 10-phase AI pipeline, then compiles with Circle |
| 2 | `auto_cxx_bridge` | Parses the safe C++ header and generates a `cxx` bridge + shim so Rust can call it |

Both stages use Google Gemini for AI-powered code generation. Stage 1 additionally requires the [Circle](https://www.circle-lang.org) compiler. Stage 2 requires Cargo.

---

## Tutorial 1 — Running the Bundled Demo

The `demo/` folder contains a minimal working example:

```
demo/
├── main.rs                 # Simple Rust entry point
└── legacy_cpp/
    ├── engine.h            # C++ class declaration
    └── engine.cpp          # C++ class implementation
```

**`demo/legacy_cpp/engine.h`:**
```cpp
#ifndef ENGINE_H
#define ENGINE_H

class Engine {
public:
    Engine();
    void start();
};

#endif
```

**`demo/legacy_cpp/engine.cpp`:**
```cpp
#include "engine.h"
#include <iostream>

Engine::Engine() {}

void Engine::start() {
    std::cout << "Engine started from C++!" << std::endl;
}
```

**`demo/main.rs`:**
```rust
fn main() {
    println!("Hello from rust!");
}
```

---

### Step 1: Dry Run (Static Analysis Only)

A dry run runs **Phase 1 only** — static Rust source analysis — with no AI calls and no compilation. It is the fastest way to verify your setup.

```
rci demo/main.rs demo/legacy_cpp --dry-run
```

**Expected output:**

```
┌──────────────────────────────────────────────────────────┐
│  rci — Rust ↔ C++ Interop                                │
└──────────────────────────────────────────────────────────┘
  Rust file  : C:\...\demo\main.rs
  C++ folder : C:\...\demo\legacy_cpp

╔══════════════════════════════════════════════════════════╗
║  Stage 1 — Progressive Safe C++ Translation (legacysafe) ║
╚══════════════════════════════════════════════════════════╝

[legacysafe] Rust source : demo\main.rs
[legacysafe] AI model    : gemini-2.5-flash
[legacysafe] Project dir : demo\legacy_cpp

[legacysafe] C++ files found (2):
[legacysafe]   * C:\...\demo\legacy_cpp\engine.h
[legacysafe]   * C:\...\demo\legacy_cpp\engine.cpp

[Phase  1] Running...
[legacysafe] Running static analysis on Rust source (no AI)...

── Dependency Report ──────────────────────────────────────
  Functions : (none detected via extern)
  Structs   : (none detected)
  Libraries : (none)
  Headers   : (none)
───────────────────────────────────────────────────────────

[Phase  1] Done.
[legacysafe] --dry-run: stopping after Phase 1 (no AI session started).
```

If you see this, your Python installation, package, and filesystem access are all working correctly.

---

### Step 2: Stage 1 Only (Safe C++ Translation)

To run only the translation pipeline (useful before Circle is installed, or to inspect the Safe C++ output before generating a bridge):

```
rci demo/main.rs demo/legacy_cpp --skip-bridge
```

This runs all 10 phases, including the Circle compile loop. During phases 2–9 you will see per-phase progress:

```
[Phase  2] Running...
[legacysafe] Sending Phase 2 prompt to AI...
[Phase  2] AI returned 2 files, wrote 2 to disk.
[Phase  2] Done.

[Phase  3] Running...
...

[Phase 10] Running...
[legacysafe] Invoking circle compiler: ./circle engine.cpp
[Compile  1] Attempting compile...
[+] Compile succeeded.
[Phase 10] Done.
```

After Stage 1, the C++ files in `demo/legacy_cpp/` will have been rewritten to Safe C++. For example, `engine.cpp` may look like:

```cpp
// Rewritten by legacysafe
#feature on safety
#include <std2.h>

Engine::Engine() safe {}

void Engine::start() safe {
    std2::print("Engine started from C++!\n");
}
```

---

### Step 3: Stage 2 Only (CXX Bridge Generation)

If you already have safe C++ files (or want to skip Stage 1 and generate a bridge from the original header directly), use `--skip-progressive`:

```
rci demo/main.rs demo/legacy_cpp --skip-progressive
```

**Expected output:**

```
[rci] Skipping Stage 1 (--skip-progressive).

╔══════════════════════════════════════════════════════════╗
║  Stage 2 — CXX Bridge Generation                         ║
╚══════════════════════════════════════════════════════════╝

[rci] Header       : C:\...\demo\legacy_cpp\engine.h
[rci] Rust project : C:\...\demo

[*] Parsing engine.h using libclang...
[*] Updating Cargo.toml with cxx dependencies...
[*] Requesting bridge generation from Gemini...
[*] Injecting generated files into project (attempt 1/3)...
[*] Updating build.rs...
[*] Validating with cargo check...
[+] Project compiles successfully!

Success! Generated safe Rust bindings and injected them into the Rust project.
```

Stage 2 writes three new files into your project:

| File | Location |
|------|----------|
| `engine_bridge.rs` | `demo/src/` |
| `engine_shim.h` | `demo/legacy_cpp/` |
| `engine_shim.cpp` | `demo/legacy_cpp/` |

And updates/creates:

| File | What changed |
|------|-------------|
| `demo/Cargo.toml` | Added `cxx` + `cxx-build` dependencies |
| `demo/build.rs` | Generated by `rci` to compile the shims |

**Generated `engine_bridge.rs` (example):**

```rust
#[cxx::bridge]
mod ffi {
    unsafe extern "C++" {
        include!("engine_shim.h");

        type Engine;

        fn new_engine() -> UniquePtr<Engine>;
        fn engine_start(engine: Pin<&mut Engine>);
    }
}
```

**Generated `engine_shim.h` (example):**

```cpp
#pragma once
#include "engine.h"
#include <memory>

std::unique_ptr<Engine> new_engine();
void engine_start(Engine& engine);
```

---

### Step 4: Full Pipeline

Run both stages end-to-end:

```
rci demo/main.rs demo/legacy_cpp
```

Equivalent to running Step 2 followed by Step 3. The terminal output will show both stage banners in sequence. On success:

```
rci pipeline complete!
```

---

## Tutorial 2 — Integrating Your Own Codebase

Suppose you have a Rust project at `my_rust_crate/` that needs to call into a C++ library at `my_rust_crate/cpp/`:

```
my_rust_crate/
├── Cargo.toml
├── src/
│   └── main.rs              ← your Rust entry point
└── cpp/
    ├── sensor.h
    └── sensor.cpp
```

**Run:**

```bash
rci my_rust_crate/src/main.rs my_rust_crate/cpp
```

`rci` will:
1. Translate all C++ files in `my_rust_crate/cpp/` to Safe C++.
2. Auto-detect `sensor.h` as the primary header (its stem matches the folder or it is the only header).
3. Generate `sensor_bridge.rs`, `sensor_shim.h`, `sensor_shim.cpp`.
4. Update `my_rust_crate/Cargo.toml` and write `my_rust_crate/build.rs`.

**If the header is ambiguous** (multiple `.h` files with no stem matching the folder name), specify it explicitly:

```bash
rci my_rust_crate/src/main.rs my_rust_crate/cpp --header my_rust_crate/cpp/sensor.h
```

**If your Rust project is not the parent of `main.rs`:**

```bash
rci src/main.rs cpp --rust-project-dir ./my_rust_crate
```

**Once done**, add the bridge module to your `main.rs`:

```rust
// src/main.rs
mod ffi {
    // Included automatically via build.rs — no manual path needed
}

fn main() {
    let mut sensor = ffi::new_sensor();
    ffi::sensor_read(sensor.pin_mut());
}
```

Then build and run:

```bash
cargo build
cargo run
```

---

## Reading the Terminal Output

```
[Phase  3] Running...           ← Phase number and status
[legacysafe] Sending Phase 3 prompt to AI...
[Phase  3] AI returned 2 files, wrote 2 to disk.   ← how many files were modified
[Phase  3] Done.

[Compile  2] Attempting compile...    ← Circle compile attempt number
[!] Compile failed (47 error lines)   ← error count sent to AI for fixing
[legacysafe] Sending 47 error lines to AI for fixing...
[Compile  3] Attempting compile...
[+] Compile succeeded.
```

| Symbol | Meaning |
|--------|---------|
| `[Phase N]` | A legacysafe pipeline phase |
| `[Compile N]` | A Circle compile attempt in Phase 10 |
| `[rci]` | Top-level rci messages |
| `[*]` | Stage 2 informational step |
| `[+]` | Success |
| `[!]` | Warning or non-fatal failure |

---

## Common Scenarios & Flags

### Change the AI model

```bash
rci main.rs ./cpp --model gemini-2.0-flash
```

Default is `gemini-2.5-flash`. Any model accessible via your Gemini API key works.

### Increase retry budget for tricky codebases

```bash
rci main.rs ./cpp --max-retries 20 --phase-timeout 900
```

Raises the Circle compile+fix loop limit to 20 rounds and the per-phase timeout to 15 minutes.

### See the AI's raw output

```bash
rci main.rs ./cpp --verbose
```

Prints the full AI response for each phase to stdout, useful for debugging unexpected code changes.

### Regenerate the bridge after manually editing the header

```bash
rci main.rs ./cpp --skip-progressive --header ./cpp/sensor.h
```

Skips all 10 translation phases and only regenerates the cxx bridge from the current header.

### Only run Phase 1 analysis (no writes, no AI)

```bash
rci main.rs ./cpp --dry-run
```

Useful to preview which C++ symbols the Rust source depends on before committing to a full run.

---

## Troubleshooting

### `circle: command not found`

The Circle compiler is not on your `PATH`. Either install it or pass the binary path:

```bash
rci main.rs ./cpp --circle-path ./tools/circle
```

### `[rci] Error: could not auto-detect a primary .h/.hpp header`

Your C++ folder has multiple headers. Specify one explicitly:

```bash
rci main.rs ./cpp --header ./cpp/mymodule.h
```

### `[rci] Stage 1 failed` after max retries

The Circle compile loop exhausted its retry budget. Options:

1. Increase `--max-retries`.
2. Inspect the last compiler output (printed when giving up) and fix the residual error manually, then re-run with `--skip-progressive`.
3. Use `--verbose` on the next run to see each AI response and identify a recurring mistake.

### `cargo check` fails in Stage 2

If Stage 2 exhausts its 3-retry bridge repair rounds:

1. The generated bridge files are still written to disk — inspect them.
2. Manually fix the `cxx`-incompatible types in the shim, then run `cargo check` yourself.
3. Re-run with `--skip-progressive` to let `rci` regenerate just the bridge from scratch.

### Quota errors from Gemini

Add more API keys to `.env` (`GEMINI_API_KEY2`, `GEMINI_API_KEY3`, etc.). `rci` rotates through them automatically on quota errors.
