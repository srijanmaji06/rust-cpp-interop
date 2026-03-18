# rust-cpp-interop

Combined tool for safe C++ translation and CXX bridge generation.

## Overview

`rci` is a unified CLI that runs two stages in sequence:

**Stage 1 – legacysafe:** Progressive AI-driven translation of legacy C++ to Safe C++.
**Stage 2 – auto_cxx_bridge:** Parses C++ headers and generates a `cxx::bridge` for Rust.

## Installation

```bash
pip install -e .
```

## Quick Start

```bash
rci engine.rs ./legacy_cpp
```
