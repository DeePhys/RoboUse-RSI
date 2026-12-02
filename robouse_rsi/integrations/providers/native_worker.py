"""Native Codex SDK + MCP worker. JSONL is the only parent-process interface.

The MCP thread never touches a simulator. Tool requests wait for receipts from
the runtime owner, including the last receipt when the environment terminates.
"""

import asyncio
import base64
import json
import os
import queue
import shutil
import socket
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4


def jsonable(value):
    value = getattr(value, "root", value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=False)
    if hasattr(value, "__dict__"):
        return {k: jsonable(v) for k, v in vars(value).items() if not k.startswith("_")}
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


class Mailbox:
    def __init__(self):
        self.pending = {}
        self.lock = threading.Lock()
        self.stopped = threading.Event()

    def emit(self, value):
        with self.lock:
            print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)

    def receive(self, message):
        with self.lock:
            target = self.pending.get(message["id"])
        if target is None:
            raise ValueError("Feedback has no pending native tool call")
        target.put(message)

    def request(self, name, arguments):
        call_id = uuid4().hex
        result = queue.Queue()
        with self.lock:
            if self.stopped.is_set():
                raise RuntimeError("Session ended; no further actions permitted")
            self.pending[call_id] = result
        try:
            self.emit({"kind": "call", "id": call_id, "name": name, "arguments": arguments})
            while True:
                try:
                    return result.get(timeout=0.2)
                except queue.Empty:
                    if self.stopped.is_set():
                        raise RuntimeError("Session ended before tool execution") from None
        finally:
            with self.lock:
                self.pending.pop(call_id, None)

    def read_parent(self):
        try:
            for line in sys.stdin:
                message = json.loads(line)
                if message["kind"] == "stop":
                    for receipt in message.get("feedback", []):
                        self.receive(receipt)
                    self.stopped.set()
                    return
                if message["kind"] != "feedback":
                    raise ValueError("Unknown parent message")
                self.receive(message)
        finally:
            self.stopped.set()


def content_blocks(receipt):
    from mcp.types import ImageContent, TextContent

    blocks = [TextContent(type="text", text=json.dumps(receipt["evidence"], ensure_ascii=False))]
    for source in receipt.get("images", []):
        if source.startswith("data:image/"):
            header, data = source.split(",", 1)
            mime = header[5:].split(";")[0]
        else:
            path = Path(source)
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            data = base64.b64encode(path.read_bytes()).decode("ascii")
        blocks.append(ImageContent(type="image", mimeType=mime, data=data))
    return blocks


def run(initial):
    import jsonschema
    import openai_codex as sdk
    import uvicorn
    from mcp.server.fastmcp import FastMCP
    from mcp.types import CallToolResult, TextContent, Tool
    from openai_codex.generated.v2_all import ReasoningEffort

    directory = Path(initial["directory"])
    config = initial["config"]
    mailbox = Mailbox()
    threading.Thread(target=mailbox.read_parent, daemon=True).start()
    definitions = {t["name"]: t for t in initial["tools"]}
    if initial.get("allow_finish", True):
        definitions["finish"] = {
            "name": "finish",
            "description": "End this task with a final report. This is not benchmark success verification.",
            "parameters": initial["result_schema"],
        }
    mcp = FastMCP("robouse_rsi", log_level="WARNING", stateless_http=True)

    @mcp._mcp_server.list_tools()
    async def list_tools():
        return [
            Tool(name=name, description=t["description"], inputSchema=t["parameters"])
            for name, t in definitions.items()
        ]

    @mcp._mcp_server.call_tool()
    async def call_tool(name, arguments):
        if name not in definitions:
            raise ValueError("Unknown capability")
        jsonschema.validate(arguments, definitions[name]["parameters"])
        if mailbox.stopped.is_set():
            raise RuntimeError("Session is closed")
        if name == "finish":
            mailbox.emit({"kind": "finish", "result": arguments})
            return [TextContent(type="text", text="Task report received.")]
        receipt = await asyncio.to_thread(mailbox.request, name, arguments)
        return CallToolResult(
            content=content_blocks(receipt),
            isError=receipt["evidence"]["outcome"]["status"] == "error",
        )

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(mcp.streamable_http_app(), log_level="warning", access_log=False)
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("MCP server did not start")
        time.sleep(0.05)
    overrides = [
        f'mcp_servers.robouse_rsi.url="http://127.0.0.1:{port}/mcp"',
        "mcp_servers.robouse_rsi.tool_timeout_sec=1500",
        'mcp_servers.robouse_rsi.default_tools_approval_mode="approve"',
        "mcp_servers.robouse_rsi.supports_parallel_tool_calls=false",
        "project_doc_max_bytes=0",
        'web_search="disabled"',
        "features.shell_tool=false",
        "features.unified_exec=false",
        "features.multi_agent=false",
        "features.multi_agent_v2=false",
        "features.skill_search=false",
        "features.skip_host_skill_discovery=true",
    ]
    for field, setting in (
        ("context_window", "model_context_window"),
        ("compact_token_limit", "model_auto_compact_token_limit"),
    ):
        if config.get(field) is not None:
            overrides.append(f"{setting}={int(config[field])}")
    env = os.environ.copy()
    for key in ("NO_PROXY", "no_proxy"):
        env[key] = env.get(key, "") + ",127.0.0.1,localhost"
    binary = config.get("binary") or shutil.which("codex")
    sdk_config = sdk.CodexConfig(
        codex_bin=binary, cwd=str(directory), env=env, config_overrides=tuple(overrides)
    )
    (directory / "request.json").write_text(
        json.dumps({k: v for k, v in initial.items() if k != "images"}, indent=2)
    )
    try:
        with sdk.Codex(config=sdk_config) as client:
            session = client.thread_start(
                model=config["model"],
                cwd=str(directory),
                approval_mode=sdk.ApprovalMode.deny_all,
                sandbox=sdk.Sandbox.read_only,
                base_instructions=initial["instructions"],
            )
            inputs = [sdk.TextInput(text=initial["prompt"])]
            for source in initial.get("images", []):
                inputs.append(
                    sdk.ImageInput(url=source)
                    if source.startswith("data:")
                    else sdk.LocalImageInput(path=source)
                )
            turn = session.turn(inputs, effort=ReasoningEffort(config.get("effort", "medium")))

            def stop():
                mailbox.stopped.wait()
                try:
                    turn.interrupt()
                except Exception:
                    pass

            threading.Thread(target=stop, daemon=True).start()
            turns = 0
            seen_usage_totals = set()
            final_message = ""
            completed = False
            with (directory / "events.jsonl").open("w") as log:
                for event in turn.stream():
                    value = {"method": event.method, "payload": jsonable(event.payload)}
                    log.write(json.dumps(value, default=str) + "\n")
                    log.flush()
                    method, payload = value.get("method"), value.get("payload") or {}
                    if method in ("thread/tokenUsage/updated", "item/completed", "turn/completed"):
                        mailbox.emit({"kind": "telemetry", "method": method, "payload": payload})
                    if method == "thread/tokenUsage/updated":
                        usage = payload.get("token_usage", {})
                        key = json.dumps(usage.get("total", usage), sort_keys=True)
                        if key not in seen_usage_totals:
                            seen_usage_totals.add(key)
                            turns += 1
                            if turns >= int(config.get("max_turns", 40)):
                                mailbox.emit(
                                    {
                                        "kind": "error",
                                        "error": "Native model response budget reached",
                                    }
                                )
                                turn.interrupt()
                                break
                    if method == "item/completed":
                        item = payload.get("item", {})
                        if item.get("type") == "agentMessage":
                            final_message = item.get("text", "")
                        if item.get("type") in ("commandExecution", "fileChange", "webSearch"):
                            turn.interrupt()
                            raise RuntimeError("Planner attempted a non-robot tool")
                    if method == "turn/completed":
                        result = payload.get("turn", {})
                        completed = result.get("status") == "completed"
                        if result.get("error"):
                            raise RuntimeError(str(result["error"]))
                    if method in ("error", "fatal") and not payload.get("will_retry"):
                        raise RuntimeError(str(payload))
            if not mailbox.stopped.is_set():
                if not completed:
                    raise RuntimeError("Native turn did not complete")
                # A textual report is not necessarily compatible with the configured result schema.
                result = {"message": final_message}
                jsonschema.validate(result, initial["result_schema"])
                mailbox.emit({"kind": "finish", "result": result})
    finally:
        mailbox.stopped.set()
        server.should_exit = True
        thread.join(timeout=3)
        sock.close()
