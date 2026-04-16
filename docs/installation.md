# Installation Guide

This document covers every dependency `rci` needs, how to install the package itself, and how to verify a working setup.

---

## Table of Contents

- [System Requirements](#system-requirements)
- [1. Python Environment](#1-python-environment)
- [2. libclang](#2-libclang)
- [3. Circle Safe C++ Compiler](#3-circle-safe-c-compiler)
- [4. Rust & Cargo](#4-rust--cargo)
- [5. Gemini API Key](#5-gemini-api-key)
- [6. Install the Package](#6-install-the-package)
- [7. Configure `.env`](#7-configure-env)
- [8. Verify the Installation](#8-verify-the-installation)

---

## System Requirements

| Dependency | Minimum Version | Required For |
|------------|----------------|-------------|
| Python | 3.10 | Running `rci` |
| setuptools | 68 | Building the package |
| libclang | any recent | Stage 2 — header parsing |
| [Circle compiler](https://www.circle-lang.org) | latest | Stage 1 — Phase 10 compile loop |
| Rust + Cargo | stable | Stage 2 — `cargo check` validation |
| Gemini API key | — | Both stages — AI code generation |

---

## 1. Python Environment

Use Python 3.10 or newer. It is recommended to work inside a virtual environment:

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

---

## 2. libclang

The `clang` Python package (installed automatically as a dependency) is a binding to `libclang`. You need the native `libclang` shared library present on your system.

**Windows**

Install [LLVM for Windows](https://releases.llvm.org/) and ensure `libclang.dll` is on your `PATH`, or set:

```powershell
$env:LIBCLANG_PATH = "C:\Program Files\LLVM\bin"
```

**macOS**

```bash
brew install llvm
export LIBCLANG_PATH=$(brew --prefix llvm)/lib
```

**Ubuntu / Debian**

```bash
sudo apt install libclang-dev
```

---

## 3. Circle Safe C++ Compiler

Stage 1's Phase 10 compiles the translated C++ using the [Circle](https://www.circle-lang.org) compiler.

1. Download the Circle binary for your platform from the [Circle releases page](https://www.circle-lang.org).
2. Place the binary somewhere on your `PATH`, **or** provide its path at runtime with `--circle-path`.

```bash
# Test that Circle is findable
circle --version
```

> **Note:** Circle is only required if you run Stage 1 to completion. You can skip Phase 10's compile loop by using `--skip-progressive` and only running Stage 2.

You also need the `libsafecxx` single-header library that ships with the [safe-cpp](https://github.com/cppalliance/safe-cpp) repository. Clone it alongside your project or configure its path:

```bash
git clone https://github.com/cppalliance/safe-cpp
```

Then set `CPP_HEADER_PATH` in `.env` to point at the single-header file (see [§7](#7-configure-env)).

---

## 4. Rust & Cargo

Stage 2 runs `cargo check` to validate the generated bridge. Install Rust via [rustup](https://rustup.rs):

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
```

Verify:

```bash
cargo --version
```

---

## 5. Gemini API Key

`rci` uses the Google Gemini API for AI-powered code generation. Keys are free at [aistudio.google.com](https://aistudio.google.com/app/apikey).

`rci` supports **up to 5 keys** and rotates through them automatically when one hits a quota limit — useful for keeping the free tier uninterrupted across long pipeline runs.

---

## 6. Install the Package

From the repository root:

```bash
# Standard install
pip install .

# Editable / development install (recommended)
pip install -e .
```

This registers the `rci` command on your `PATH` via the `[project.scripts]` entry in `pyproject.toml`.

---

## 7. Configure `.env`

Create or edit `.env` in the project root:

```dotenv
# ── Gemini API Keys ────────────────────────────────────────────
# Fill in 1–5 keys. rci tries them in order on quota errors.
GEMINI_API_KEY1=AIza...
GEMINI_API_KEY2=                  # leave blank if unused
GEMINI_API_KEY3=
GEMINI_API_KEY4=
GEMINI_API_KEY5=

# ── Stage 1 ───────────────────────────────────────────────────
# Path to the Circle Safe C++ compiler binary
CIRCLE_PATH=./circle

# Path to the libsafecxx single-header (used by Circle's -I flag)
CPP_HEADER_PATH=./safe-cpp/libsafecxx/single-header/std2.h
```

`rci` walks up the directory tree from its install location to find `.env`, so placing it at the project root is sufficient regardless of where you invoke the command.

---

## 8. Verify the Installation

```bash
# Check the CLI is available
rci --help

# Run the dry-run demo (Phase 1 static analysis only — no AI, no compiler)
rci demo/main.rs demo/legacy_cpp --dry-run
```

A successful dry run prints the dependency report and exits cleanly with no errors, confirming Python, the package, and the Rust source parsing all work before you spend any API quota.
