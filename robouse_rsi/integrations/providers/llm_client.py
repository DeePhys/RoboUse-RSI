"""Python entry point for the configured Qwen and Responses judge clients.

The upstream clients are executable scripts, so they run in a child process.
Their image-marker handling, retries, transcripts and response shape are kept.
Codex structured decisions use the independent codex_structured service adapter.
"""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

from robouse_rsi.integrations.providers.judge_contracts import JudgeResponse, SessionInput


class LLMClient:
    def __init__(
        self,
        engine: str = "qwen",
        *,
        model: str | None = None,
        effort: str = "medium",
        timeout: int = 600,
        retries: int = 2,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        if engine not in ("qwen", "api"):
            raise ValueError(
                "LLMClient engine must be qwen or api; use codex_structured for Codex decisions"
            )
        if timeout < 1 or retries < 0:
            raise ValueError("timeout must be positive and retries nonnegative")
        self.engine = engine
        self.model = model or ("qwen38" if engine == "qwen" else "gpt-6-astra")
        self.effort = effort
        self.timeout = timeout
        self.retries = retries
        self.environment = dict(environment or {})

    def complete(
        self, context: SessionInput, *, output: str | Path, think: bool = False
    ) -> JudgeResponse:
        """Save a response and return it; Qwen transcripts remain beside output.

        ``session_id`` is a local transcript path for Qwen and a response ID for
        the API engine, exactly as in the existing judge driver. Service errors
        remain in the upstream ``result`` error envelope for the caller to handle.
        """
        if think and self.engine != "qwen":
            raise ValueError("think is a Qwen option; use effort for the API engine")
        output_path = Path(output).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        engine = "qwen" if self.engine == "qwen" else "responses"
        # Avoid stale output when a failed child exits before writing its response.
        with tempfile.TemporaryDirectory(prefix="judge-request-", dir=output_path.parent) as temp:
            prompt_path = Path(temp) / "prompt.txt"
            response_path = Path(temp) / "response.json"
            prompt_path.write_text(context.prompt, encoding="utf-8")
            argv = [
                sys.executable,
                "-m",
                "robouse_rsi.cli.main",
                "judge-api",
                engine,
                "--prompt",
                str(prompt_path),
                "--out",
                str(response_path),
                "--model",
                self.model,
                "--effort",
                self.effort,
                "--timeout",
                str(self.timeout),
                "--retries",
                str(self.retries),
            ]
            if context.image is not None:
                image = Path(context.image).resolve()
                if not image.is_file():
                    raise FileNotFoundError(image)
                argv += ["--image", str(image)]
            if context.session_id:
                session_id = context.session_id
                if self.engine == "qwen":
                    transcript = Path(session_id).resolve()
                    if not transcript.is_file():
                        raise FileNotFoundError(transcript)
                    session_id = str(transcript)
                argv += ["--resume", session_id]
            elif self.engine == "qwen":
                # qwen_call otherwise creates its transcript beside the temporary
                # response. An explicit path keeps continuation after cleanup.
                # A fresh file also starts a new conversation when an output
                # filename is reused; an existing session requires session_id.
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    prefix="qwen-session-",
                    suffix=".json",
                    dir=output_path.parent,
                    delete=False,
                ) as stream:
                    stream.write("[]")
                    transcript = Path(stream.name)
                argv += ["--resume", str(transcript)]
            if self.engine == "qwen":
                argv += ["--think", "1" if think else "0"]
            subprocess.run(argv, check=True, env={**os.environ, **self.environment})
            record = json.loads(response_path.read_text(encoding="utf-8"))
            output_path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        return record
