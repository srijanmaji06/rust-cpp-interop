"""
Integration smoke-test for the rust_cpp_interop package.

Run from the project root (with the package installed via `pip install -e .`):

    python src/rust_cpp_interop/ai_agent/test_dual.py

With real Gemini API keys in .env both tests hit the real API.
Set MOCK_GEMINI=1 to skip network calls entirely:

    $env:MOCK_GEMINI = "1"
    python src/rust_cpp_interop/ai_agent/test_dual.py
"""
import os
import sys
import json
import subprocess

# ─────────────────────────────────────────────────────────────────────────────
# 1. ai_agent — basic generate() smoke-test
# ─────────────────────────────────────────────────────────────────────────────
print("====================================")
print("1. Testing ai_agent")
print("====================================")

try:
    from rust_cpp_interop.ai_agent import generate, generate_with_history, load_api_keys

    keys = load_api_keys()
    mock = os.environ.get("MOCK_GEMINI") == "1"

    if mock:
        print("✓ ai_agent imported successfully (MOCK_GEMINI=1, skipping real API call)")
    elif keys:
        # Very short prompt — just confirm we get a non-empty string back
        response = generate("Reply with only the word: OK", system="")
        assert isinstance(response, str) and len(response) > 0, "Empty response from Gemini"
        print(f"✓ ai_agent.generate() returned a response ({len(response)} chars)")
    else:
        print("⚠  No GEMINI_API_KEY found — skipping live AI call (set MOCK_GEMINI=1 or add keys to .env)")

except Exception as e:
    print(f"✗ ai_agent test failed: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# 2. auto_cxx_bridge — BridgeGenerator in mock mode
# ─────────────────────────────────────────────────────────────────────────────
print("\n====================================")
print("2. Testing auto_cxx_bridge (mock)")
print("====================================")

try:
    os.environ["MOCK_GEMINI"] = "1"

    from rust_cpp_interop.auto_cxx_bridge.generator import BridgeGenerator

    sample_digest = json.dumps({
        "file": "math.h",
        "classes": [
            {
                "name": "Math",
                "methods": [
                    {"name": "add", "is_constructor": False, "signature": "int add ( int a , int b )"},
                ],
            }
        ],
    })

    gen = BridgeGenerator()
    files = gen.generate(sample_digest, "math")

    assert any(f.endswith(".rs")  for f in files), "Missing .rs file"
    assert any(f.endswith(".h")   for f in files), "Missing .h file"
    assert any(f.endswith(".cpp") for f in files), "Missing .cpp file"

    print(f"✓ BridgeGenerator returned {len(files)} files: {list(files.keys())}")

except Exception as e:
    print(f"✗ auto_cxx_bridge test failed: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# 3. legacysafe — dry-run via subprocess (Phase 1 static analysis, no AI)
# ─────────────────────────────────────────────────────────────────────────────
print("\n====================================")
print("3. Testing legacysafe (dry-run)")
print("====================================")

try:
    from rust_cpp_interop.legacysafe.cli import resolve_rs_path  # noqa: F401 — just confirm import
    print("✓ rust_cpp_interop.legacysafe.cli imported successfully")

    python_exe = sys.executable
    project_root = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
    project_root = os.path.realpath(project_root)

    # Create a tiny temporary Rust file for the dry-run test
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".rs", mode="w", delete=False) as tf:
        tf.write('extern "C" { fn add(a: i32, b: i32) -> i32; }\n')
        tmp_rs = tf.name

    result = subprocess.run(
        [python_exe, "-m", "rust_cpp_interop.legacysafe", tmp_rs, "--dry-run"],
        cwd=project_root,
        capture_output=True,
        text=True,
        timeout=30,
    )

    os.unlink(tmp_rs)  # clean up temp file

    if result.returncode == 0:
        print("✓ legacysafe Phase 1 dry-run completed successfully")
        for line in result.stdout.splitlines()[:6]:
            if line.strip():
                print("   ", line)
        if len(result.stdout.splitlines()) > 6:
            print("    ...")
    else:
        print(f"✗ legacysafe dry-run failed (exit {result.returncode}):")
        print(result.stderr[:800])

except Exception as e:
    print(f"✗ legacysafe test failed: {e}")


print("\n✅  Integration smoke-test complete.")
