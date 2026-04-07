import subprocess
import time

# Windows-specific file-locking sentinel.  When cargo's parallel compilation
# jobs race over shared artifacts in target/ the OS raises error 32 ("The
# process cannot access the file because it is being used by another process").
# We detect that transient condition and retry rather than immediately failing.
_LOCK_SENTINELS = (
    "os error 32",                    # Windows locked-file error code
    "failed to write",                # rmeta write race
    "failed to remove",               # .o remove race
    "access is denied",               # alternate wording
)

_MAX_LOCK_RETRIES = 4   # how many times to retry on a pure lock error
_LOCK_RETRY_DELAY = 3   # seconds to wait between retries


class Validator:
    def __init__(self):
        # We rely on 'cargo' being in PATH
        pass

    def validate_project(self, project_dir: str) -> tuple[bool, str]:
        """
        Validates the generated files by running `cargo check` inside the
        actual project directory.

        On Windows, cargo's parallel build can hit transient file-lock errors
        (os error 32).  We detect those and retry automatically up to
        _MAX_LOCK_RETRIES times with a short delay, then fall back to a
        single-job build if they persist.

        Returns (success: bool, error_message: str)
        """
        # First pass: try with default parallelism, retrying on lock errors.
        for attempt in range(1, _MAX_LOCK_RETRIES + 1):
            success, err = self._run_cargo_check(project_dir, jobs=None)
            if success:
                return True, ""

            if self._is_lock_error(err):
                if attempt < _MAX_LOCK_RETRIES:
                    print(
                        f"[validator] Windows file-lock detected (os error 32), "
                        f"retrying in {_LOCK_RETRY_DELAY}s "
                        f"(attempt {attempt}/{_MAX_LOCK_RETRIES})..."
                    )
                    time.sleep(_LOCK_RETRY_DELAY)
                    continue
                # Last lock-retry: fall through to single-job mode
                break
            else:
                # Real compilation error – return immediately.
                return False, err

        # Final fallback: serialize the build with --jobs 1 to avoid races.
        print("[validator] Falling back to --jobs 1 to avoid Windows file-lock race...")
        return self._run_cargo_check(project_dir, jobs=1)

    # ------------------------------------------------------------------ #
    # Internal helpers                                                     #
    # ------------------------------------------------------------------ #

    def _run_cargo_check(self, project_dir: str, jobs: int | None) -> tuple[bool, str]:
        cmd = ["cargo", "check", "--color", "never"]
        if jobs is not None:
            cmd += ["--jobs", str(jobs)]
        try:
            result = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                return True, ""
            return False, result.stderr
        except FileNotFoundError:
            return False, "Error: `cargo` not found in PATH. Please ensure Rust is installed."
        except Exception as e:
            return False, f"Unexpected error while validating project: {e}"

    @staticmethod
    def _is_lock_error(stderr: str) -> bool:
        lower = stderr.lower()
        return any(s in lower for s in _LOCK_SENTINELS)
