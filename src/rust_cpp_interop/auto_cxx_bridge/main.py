import os
import sys
import json
import click
from rust_cpp_interop.auto_cxx_bridge.parser import ASTExtractor
from rust_cpp_interop.auto_cxx_bridge.generator import BridgeGenerator
from rust_cpp_interop.auto_cxx_bridge.validator import Validator
from rust_cpp_interop.auto_cxx_bridge.modifier import ProjectModifier

MAX_RETRIES = 3

@click.group()
def cli():
    pass

@cli.command()
@click.argument('header_path', type=click.Path(exists=True))
@click.option('--project-dir', type=click.Path(exists=True), required=True, help="Directory of the target Rust project (containing Cargo.toml)")
def link(header_path, project_dir):
    if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GEMINI_API_KEY1") and not os.environ.get("MOCK_GEMINI"):
         click.secho("Error: GEMINI_API_KEY environment variable is missing.", fg="red", err=True)
         sys.exit(1)

    click.echo(f"[*] Parsing {header_path} using libclang...")
    extractor = ASTExtractor(header_path)
    try:
        digest = extractor.extract()
    except Exception as e:
        click.secho(f"[!] Parsing failed: {e}", fg="red")
        sys.exit(1)
        
    json_digest = json.dumps(digest, indent=2)
    module_name = os.path.splitext(os.path.basename(header_path))[0]
    
    generator = BridgeGenerator()
    validator = Validator()
    modifier = ProjectModifier(project_dir)
    
    click.echo("[*] Updating Cargo.toml with dependencies...")
    modifier.ensure_cargo_toml()
    
    click.echo("[*] Requesting generation from Gemini (via ai_agent)...")
    files = generator.generate(json_digest, module_name)
    
    success = False
    
    src_dir = os.path.join(project_dir, "src")
    os.makedirs(src_dir, exist_ok=True)
    header_dir = os.path.dirname(os.path.abspath(header_path))
    
    for attempt in range(1, MAX_RETRIES + 1):
        click.echo(f"[*] Extracting generated files and injecting into project (Attempt {attempt}/{MAX_RETRIES})...")
        
        rust_file = next((f for f in files if f.endswith('.rs')), None)
        cpp_shim_h = next((f for f in files if f.endswith('.h')), None)
        cpp_shim_cpp = next((f for f in files if f.endswith('.cpp')), None)
        
        if not rust_file or not cpp_shim_h or not cpp_shim_cpp:
            click.secho(f"[!] Generation error: Expected 3 files (.rs, .h, .cpp), but got: {list(files.keys())}", fg="red")
            sys.exit(1)
            
        bridge_rs_path = os.path.join(src_dir, rust_file)
        with open(bridge_rs_path, 'w') as f:
            f.write(files[rust_file])
            
        shim_h_path = os.path.join(header_dir, cpp_shim_h)
        with open(shim_h_path, 'w') as f:
            f.write(files[cpp_shim_h])
            
        shim_cpp_path = os.path.join(header_dir, cpp_shim_cpp)
        with open(shim_cpp_path, 'w') as f:
            f.write(files[cpp_shim_cpp])
            
        target_cpp_path = os.path.abspath(header_path).replace(".h", ".cpp")
        cpp_sources_to_compile = [shim_cpp_path]
        if os.path.exists(target_cpp_path):
            cpp_sources_to_compile.append(target_cpp_path)
            
        bridge_rs_rel = os.path.relpath(bridge_rs_path, project_dir)
        cpp_srcs_rel = [os.path.relpath(p, project_dir) for p in cpp_sources_to_compile]
        include_dir_rel = os.path.relpath(header_dir, project_dir)
        
        click.echo("[*] Updating build.rs with new sources...")
        modifier.write_or_update_build_rs(bridge_rs_rel, cpp_srcs_rel, [include_dir_rel])

        click.echo(f"[*] Validating project compilation with cargo check...")
        success, err_msg = validator.validate_project(project_dir)
        
        if success:
            click.echo(click.style(f"[+] Output compiles successfully!", fg="green"))
            break
        else:
            click.echo(click.style(f"[!] Compilation failed:\n{err_msg}", fg="yellow"))
            if attempt == MAX_RETRIES:
                click.secho(f"[!] Reached max retries. Failing.", fg="red")
                break
            
            click.echo("[*] Prompting LLM with the error logs for correction...")
            files = generator.fix(json_digest, files, err_msg, module_name)

    if not success:
        sys.exit(1)

    click.echo(click.style("\nSuccess! Generated safe Rust bindings and injected them into the project.", fg="green", bold=True))

if __name__ == '__main__':
    cli()
