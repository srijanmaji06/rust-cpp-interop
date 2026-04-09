import os
import re

class ProjectModifier:
    def __init__(self, project_dir):
        self.project_dir = project_dir
        self.cargo_toml_path = os.path.join(project_dir, "Cargo.toml")
        self.build_rs_path = os.path.join(project_dir, "build.rs")

    def ensure_cargo_toml(self):
        """Creates a basic Cargo.toml if missing (e.g., test case 8), or injects cxx dependencies."""
        if not os.path.exists(self.cargo_toml_path):
            # Create a fallback Cargo.toml if it simply doesn't exist
            content = f"""[package]
name = "auto_generated_project"
version = "0.1.0"
edition = "2021"

[dependencies]
cxx = "1.0"

[build-dependencies]
cxx-build = "1.0"
"""
            with open(self.cargo_toml_path, "w") as f:
                f.write(content)

        with open(self.cargo_toml_path, "r") as f:
            content = f.read()

        # A very basic text manipulation to add dependencies if they don't exist
        
        # Inject [dependencies]
        if "[dependencies]" not in content:
            content += "\n[dependencies]\ncxx = \"1.0\"\n"
        elif "cxx =" not in content and 'cxx=' not in content:
            content = content.replace("[dependencies]", "[dependencies]\ncxx = \"1.0\"")
            
        # Inject [build-dependencies]
        if "[build-dependencies]" not in content:
            content += "\n[build-dependencies]\ncxx-build = \"1.0\"\n"
        elif "cxx-build =" not in content and 'cxx-build=' not in content:
            content = content.replace("[build-dependencies]", "[build-dependencies]\ncxx-build = \"1.0\"")

        with open(self.cargo_toml_path, "w") as f:
            f.write(content)
            
        # Ensure that Cargo won't fail due to a missing source structure
        src_dir = os.path.join(self.project_dir, "src")
        main_rs = os.path.join(src_dir, "main.rs")
        lib_rs = os.path.join(src_dir, "lib.rs")
        if not os.path.exists(main_rs) and not os.path.exists(lib_rs):
            os.makedirs(src_dir, exist_ok=True)
            with open(lib_rs, "w") as f:
                f.write("// auto-generated lib root\n")

    def write_or_update_build_rs(self, bridge_rs_rel_path, cpp_source_files_rel_paths, include_dirs_rel):
        """Writes or overwrites build.rs with a fresh cxx_build block."""

        # Rust string literals don't support Windows backslash escapes like \e or \l.
        # Convert all paths to use forward slashes, which work on all platforms in Rust/Cargo.
        bridge_rs_rel_path = bridge_rs_rel_path.replace("\\", "/")
        cpp_source_files_rel_paths = [p.replace("\\", "/") for p in cpp_source_files_rel_paths]
        include_dirs_rel = [p.replace("\\", "/") for p in include_dirs_rel]

        cxx_build_code = f"""
    // auto-cxx-bridge generated build commands
    cxx_build::bridge("{bridge_rs_rel_path}")
"""
        for cpp_file in cpp_source_files_rel_paths:
            cxx_build_code += f'        .file("{cpp_file}")\n'

        cxx_build_code += '        .include(".")\n'
        for include_dir in include_dirs_rel:
            cxx_build_code += f'        .include("{include_dir}")\n'
        cxx_build_code += '        .flag_if_supported("-std=c++17")\n'
        cxx_build_code += '        .compile("cxxbridge_lib");\n'

        # Always write a fresh build.rs — never append.  Appending causes duplicate
        # cxx_build::bridge() calls when the pipeline retries on compilation errors.
        content = f"""fn main() {{
{cxx_build_code}
}}
"""
        with open(self.build_rs_path, "w") as f:
            f.write(content)

