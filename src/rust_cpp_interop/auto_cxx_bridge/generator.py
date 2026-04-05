import os

from rust_cpp_interop.ai_agent import generate, generate_with_history

PROMPT_TEMPLATE = """
You are an expert systems programmer specializing in C++ and Rust interoperability.
Your task is to write a safe `cxx` bridge and the necessary C++ shims for the following C++ module.

# Target Module Overview
{json_digest}

# Requirements
1. **cxx Constraints**: The `cxx` crate only supports a limited set of types natively. If the C++ module uses types like `std::vector`, `std::map`, or raw pointers (`int*`), you MUST write a C++ "shim" file that converts these types into `cxx`-friendly types like `rust::Vec`, `rust::Slice`, `rust::String`, or smart pointers.
   - **CRITICAL**: To return a `rust::Vec<T>` from C++, you MUST construct it empty (`rust::Vec<T> vec;`), and use `vec.push_back(item);`. DO NOT use `reserve_total`, `push`, or pass a `std::vector` to the constructor.
2. **The Shim**: 
   - Write a `{module_name}_shim.h` header defining the shim functions. It MUST start with `#pragma once`.
   - Write a `{module_name}_shim.cpp` implementing them. They should delegate to the original class. Constructor shims should return `std::unique_ptr<TargetClass>`.
3. **The Bridge**: Write a `{module_name}_bridge.rs` containing the `#[cxx::bridge]` module. It should declare the opaque C++ types and the shim functions. 
   - Include the exact header file name ONLY: `include!("{module_name}_shim.h");`
   - DO NOT write method implementations inside the bridge. 
   - Write `type TargetClass;` for opaque types. Do NOT write `impl TargetClass;` or `impl TargetClass {{}}`

# Output Format
You MUST output EXACTLY three files. Wrap each file's content in markdown code blocks labeled with the exact path. DO NOT provide extra conversational text.

Example format:
```cpp
// {module_name}_shim.h
...
```
```cpp
// {module_name}_shim.cpp
...
```
```rust
// {module_name}_bridge.rs
...
```
"""

SYSTEM_PROMPT = "You are an expert systems programmer specializing in C++ and Rust interoperability via the cxx crate."


def _parse_code_blocks(text):
    files = {}
    current_file = None
    current_content = []
    is_in_code_block = False

    for line in text.splitlines():
        if line.startswith("```"):
            if is_in_code_block:
                if current_file:
                    files[current_file] = "\n".join(current_content)
                current_file = None
                current_content = []
            is_in_code_block = not is_in_code_block
            continue

        if is_in_code_block:
            if current_file is None and line.startswith("// "):
                current_file = line.strip("// ").strip()
            elif current_file is not None:
                current_content.append(line)

    return files


class BridgeGenerator:
    def __init__(self, api_key=None):
        self.mock_mode = os.environ.get("MOCK_GEMINI") == "1"
        self._history = []

    def generate(self, json_digest, module_name="target"):
        if self.mock_mode:
            return {
                f"{module_name}_shim.h": f"""#pragma once
#include "{module_name}.h"
#include <memory>
std::unique_ptr<Sensor> new_sensor();
void sensor_read(Sensor& s);
""",
                f"{module_name}_shim.cpp": f"""#include "{module_name}_shim.h"
std::unique_ptr<Sensor> new_sensor() {{ return std::make_unique<Sensor>(); }}
void sensor_read(Sensor& s) {{ s.read(); }}
""",
                f"{module_name}_bridge.rs": f"""#[cxx::bridge]
mod ffi {{
    unsafe extern "C++" {{
        include!("cpp/{module_name}_shim.h");
        type Sensor;
        fn new_sensor() -> UniquePtr<Sensor>;
        fn sensor_read(s: Pin<&mut Sensor>);
    }}
}}
"""
            }

        prompt = PROMPT_TEMPLATE.format(
            json_digest=json_digest,
            module_name=module_name
        )

        text = generate(prompt, system=SYSTEM_PROMPT)

        self._history = [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": text},
        ]

        return _parse_code_blocks(text)

    def fix(self, json_digest, files, err_msg, module_name="target"):
        import json
        correction_prompt = f"""
I previously asked you to generate a cxx bridge for this json digest:
{json_digest}

You generated these files:
{json.dumps(files, indent=2)}

However, compilation failed with this error:
{err_msg}

Please fix the files to resolve the compiler errors. 
You MUST output EXACTLY three files. Wrap each file's content in markdown code blocks. The VERY FIRST LINE of each code block MUST be a comment with the exact file path (e.g., `// filename.ext`). DO NOT provide extra conversational text.

Example format:
```cpp
// {module_name}_shim.h
...
```
```cpp
// {module_name}_shim.cpp
...
```
```rust
// {module_name}_bridge.rs
...
```
"""
        self._history.append({"role": "user", "content": correction_prompt})
        text = generate_with_history(self._history, system=SYSTEM_PROMPT)
        self._history.append({"role": "assistant", "content": text})

        return _parse_code_blocks(text)
