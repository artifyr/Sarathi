import atexit
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_SERVER_MAP: Dict[str, Tuple[str, List[str], str]] = {
    ".py": ("pyright", ["pyright-langserver", "--stdio"], "python"),
    ".ts": ("ts", ["typescript-language-server", "--stdio"], "typescript"),
    ".tsx": ("ts", ["typescript-language-server", "--stdio"], "typescriptreact"),
    ".js": ("ts", ["typescript-language-server", "--stdio"], "javascript"),
    ".jsx": ("ts", ["typescript-language-server", "--stdio"], "javascriptreact"),
}

_CLIENTS_LOCK = threading.Lock()
_CLIENTS: Dict[Tuple[str, str], "StdioLSPClient"] = {}


def _encode_lsp_message(payload: dict) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return header + body


def parse_lsp_diagnostics(params: dict) -> List[str]:
    """Formats an LSP publishDiagnostics notification payload into concise strings."""
    diagnostics = params.get("diagnostics") or []
    lines: List[str] = []
    for diag in diagnostics[:10]:
        sev_map = {1: "ERROR", 2: "WARNING", 3: "INFO", 4: "HINT"}
        sev = sev_map.get(diag.get("severity", 1), "DIAG")
        pos = (diag.get("range") or {}).get("start") or {}
        line_no = int(pos.get("line", 0)) + 1
        col_no = int(pos.get("character", 0)) + 1
        msg = str(diag.get("message", "")).replace("\n", " ").strip()
        lines.append(f"[{sev}] L{line_no}:{col_no} {msg}")
    return lines


class StdioLSPClient:
    """Lightweight JSON-RPC stdio LSP client reused per (workspace_root, server_key)."""

    def __init__(self, workspace_root: str, cmd: List[str], server_key: str):
        self.workspace_root = str(Path(workspace_root).resolve())
        self.cmd = cmd
        self.server_key = server_key
        self._lock = threading.Lock()
        self._req_id = 0
        self._opened_uris = set()
        self._versions: Dict[str, int] = {}
        self._proc: Optional[subprocess.Popen] = None
        self._diagnostics: Dict[str, List[str]] = {}
        self._diag_event = threading.Event()
        self._reader_thread: Optional[threading.Thread] = None
        self._alive = False

    def start(self) -> bool:
        if self._alive and self._proc and self._proc.poll() is None:
            return True
        if not shutil.which(self.cmd[0]):
            return False
        try:
            kwargs = {
                "cwd": self.workspace_root,
                "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.DEVNULL,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            self._proc = subprocess.Popen(self.cmd, **kwargs)
            self._alive = True
            self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
            self._reader_thread.start()
            self._send_request(
                "initialize",
                {
                    "processId": os.getpid(),
                    "rootUri": Path(self.workspace_root).as_uri(),
                    "capabilities": {},
                },
            )
            self._send_notification("initialized", {})
            return True
        except Exception:
            self.shutdown()
            return False

    def _send(self, payload: dict) -> None:
        if not self._proc or not self._proc.stdin:
            return
        try:
            self._proc.stdin.write(_encode_lsp_message(payload))
            self._proc.stdin.flush()
        except Exception:
            self._alive = False

    def _send_request(self, method: str, params: dict) -> int:
        self._req_id += 1
        req_id = self._req_id
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        return req_id

    def _send_notification(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _read_loop(self) -> None:
        while self._alive and self._proc and self._proc.stdout:
            try:
                content_length = 0
                while True:
                    line = self._proc.stdout.readline()
                    if not line:
                        self._alive = False
                        return
                    if line in (b"\r\n", b"\n"):
                        break
                    decoded = line.decode("ascii", errors="ignore").strip()
                    if decoded.lower().startswith("content-length:"):
                        content_length = int(decoded.split(":", 1)[1].strip())
                if content_length <= 0:
                    continue
                body = self._proc.stdout.read(content_length)
                if not body:
                    self._alive = False
                    return
                msg = json.loads(body.decode("utf-8", errors="replace"))
                if msg.get("method") == "textDocument/publishDiagnostics":
                    params = msg.get("params") or {}
                    uri = params.get("uri", "")
                    if uri:
                        self._diagnostics[uri] = parse_lsp_diagnostics(params)
                        self._diag_event.set()
            except Exception:
                self._alive = False
                return

    def query_diagnostics(self, file_path: Path, language_id: str, timeout_seconds: float = 2.0) -> List[str]:
        with self._lock:
            if not self.start():
                return []
            try:
                text = file_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return []

            uri = file_path.resolve().as_uri()
            self._diag_event.clear()
            if uri not in self._opened_uris:
                self._opened_uris.add(uri)
                self._versions[uri] = 1
                self._send_notification(
                    "textDocument/didOpen",
                    {
                        "textDocument": {
                            "uri": uri,
                            "languageId": language_id,
                            "version": 1,
                            "text": text,
                        }
                    },
                )
            else:
                ver = self._versions.get(uri, 1) + 1
                self._versions[uri] = ver
                self._send_notification(
                    "textDocument/didChange",
                    {
                        "textDocument": {"uri": uri, "version": ver},
                        "contentChanges": [{"text": text}],
                    },
                )

            deadline = time.monotonic() + max(0.1, timeout_seconds)
            while time.monotonic() < deadline:
                if self._diag_event.wait(timeout=0.15):
                    if uri in self._diagnostics:
                        return list(self._diagnostics[uri])
                    self._diag_event.clear()
            return list(self._diagnostics.get(uri, []))

    def shutdown(self) -> None:
        self._alive = False
        proc = self._proc
        self._proc = None
        if not proc:
            return
        try:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True,
                        timeout=3,
                    )
                else:
                    proc.terminate()
                    proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def get_diagnostics_for_file(
    file_path: str,
    workspace_root: Optional[str] = None,
    timeout_seconds: float = 2.0,
) -> List[str]:
    """
    Queries a reusable stdio LSP client for diagnostics on `file_path`.
    Returns an empty list gracefully if no language server is installed or supported.
    """
    fpath = Path(file_path).resolve()
    spec = _SERVER_MAP.get(fpath.suffix.lower())
    if not spec:
        return []
    server_key, cmd, lang_id = spec
    if not shutil.which(cmd[0]):
        return []

    ws_root = str(Path(workspace_root or fpath.parent).resolve())
    cache_key = (ws_root, server_key)
    with _CLIENTS_LOCK:
        client = _CLIENTS.get(cache_key)
        if client is None:
            client = StdioLSPClient(ws_root, cmd, server_key)
            _CLIENTS[cache_key] = client
    return client.query_diagnostics(fpath, lang_id, timeout_seconds=timeout_seconds)


def shutdown_all_lsp_clients() -> None:
    """Terminates all cached LSP subprocesses cleanly on interpreter exit."""
    with _CLIENTS_LOCK:
        clients = list(_CLIENTS.values())
        _CLIENTS.clear()
    for client in clients:
        client.shutdown()


atexit.register(shutdown_all_lsp_clients)
