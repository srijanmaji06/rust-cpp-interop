"""
legacysafe.session — Stateless LLM session backed by ai_agent library.

Each phase prompt is sent as an independent, single-turn call.
No conversation history is maintained between phases.
This keeps context windows small, latency low, and cost minimal.
"""
from __future__ import annotations

from rust_cpp_interop.ai_agent import generate_with_history


SYSTEM_PROMPT = (
    "You are the legacysafe AI assistant. You translate legacy C++ code into Safe C++ "
    "(Circle compiler dialect). You receive file contents embedded in prompts and return "
    "modified files as markdown code blocks. The FIRST LINE inside each code block must be "
    "a comment with the EXACT absolute file path (e.g., `// C:/path/to/file.cpp`).\n\n"
    "Rules:\n"
    "- Do NOT add ANY comments to the generated code. Zero comments except the path line.\n"
    "- Do NOT explain your reasoning or describe changes.\n"
    "- If no changes are needed for a phase, print ONLY the sentinel token.\n"
    "- Return ONLY the modified files as code blocks, then the sentinel token.\n"
)


def _parse_file_blocks(response: str) -> dict[str, str]:
    """Extract files from markdown code blocks in the AI response.

    Each code block must have a path comment as its first line:
        ```cpp
        // C:/absolute/path/to/file.cpp
        <file content>
        ```

    Returns {absolute_path: content}.
    """
    files: dict[str, str] = {}
    current_file = None
    current_content: list[str] = []
    in_block = False

    for line in response.splitlines():
        if line.startswith("```"):
            if in_block:
                if current_file:
                    files[current_file] = "\n".join(current_content)
                current_file = None
                current_content = []
            in_block = not in_block
            continue

        if in_block:
            if current_file is None and line.startswith("// "):
                path = line[3:].strip()
                if path and ("/" in path or "\\" in path):
                    current_file = path
                else:
                    current_content.append(line)
            elif current_file is not None:
                current_content.append(line)

    return files


class LegacysafeSession:
    """Stateless LLM session for the legacysafe pipeline.

    Every call to send_phase_prompt is an independent API call with no
    accumulated history. The full C++ file contents are embedded directly
    in each prompt, so the AI always has all the context it needs.

    Usage:
        with LegacysafeSession() as session:
            response = session.send_phase_prompt(prompt, phase_n=2)
            files = session.extract_files(response)
    """

    def __init__(self, system_prompt: str = SYSTEM_PROMPT):
        self._system = system_prompt

    def start(self) -> None:
        pass  # nothing to initialise

    def close(self) -> None:
        pass  # nothing to clean up

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.close()

    def send_phase_prompt(self, prompt: str, phase_n: int) -> str:
        """Send a single, stateless prompt to the AI and return the response.

        Each call is independent — no history from previous phases is sent.
        """
        messages = [{"role": "user", "content": prompt}]
        return generate_with_history(messages, system=self._system)

    def send_error_fix_prompt(
        self,
        errors: str,
        attempt: int,
        cpp_files: dict[str, str] | None = None,
    ) -> str:
        """Ask the AI to fix circle compiler errors.

        The current state of the C++ files is embedded in the prompt so the
        AI can fix them without any session memory.
        """
        from rust_cpp_interop.legacysafe.phases import _cpp_context

        cpp_block = _cpp_context(cpp_files) if cpp_files else "(No C++ file contents provided.)\n"
        fix_prompt = (
            f"The circle Safe C++ compiler produced the following errors "
            f"(attempt #{attempt}):\n\n"
            f"```\n{errors}\n```\n\n"
            f"## Current C++ Files (full content)\n\n"
            f"{cpp_block}\n"
            "Please analyse these compilation errors and fix them in the target C++ files above.\n"
            "Apply the minimum necessary changes to make the code compile correctly.\n"
            "Return each fixed file as a markdown code block with the absolute path as the first comment line.\n"
            f"When all fixes are applied, print exactly:\n[FIX_{attempt}_COMPLETE]\n"
        )
        return self.send_phase_prompt(fix_prompt, phase_n=10)

    @staticmethod
    def extract_files(response: str) -> dict[str, str]:
        return _parse_file_blocks(response)
