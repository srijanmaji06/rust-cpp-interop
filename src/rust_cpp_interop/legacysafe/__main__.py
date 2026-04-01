"""legacysafe — allow `python -m legacysafe <filename.rs>` invocation."""
from rust_cpp_interop.legacysafe.cli import main

if __name__ == "__main__":
    main()
