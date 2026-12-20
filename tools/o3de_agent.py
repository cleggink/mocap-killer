"""Minimal AgentServer client (length-prefixed JSON) for the QA harness.

Speaks the AI Companion gem protocol directly: 4-byte big-endian length + UTF-8 JSON.
Usage:
    python3 tools/o3de_agent.py 'print("hi")'
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import sys
import uuid

HOST = os.environ.get("O3DE_EDITOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("O3DE_EDITOR_PORT", "4600"))


def _recv(sock: socket.socket, count: int) -> bytes:
    chunks, remaining = [], count
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("AgentServer closed the connection mid-frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def request(request_type: str, timeout: float = 180.0, **fields):
    body = {"id": uuid.uuid4().hex[:16], "type": request_type, **fields}
    payload = json.dumps(body).encode("utf-8")
    with socket.create_connection((HOST, PORT), timeout=timeout) as sock:
        sock.sendall(struct.pack(">I", len(payload)) + payload)
        (length,) = struct.unpack(">I", _recv(sock, 4))
        return json.loads(_recv(sock, length).decode("utf-8"))


def execute_python(script: str, timeout: float = 180.0):
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    return request("execute_python", timeout=timeout, script=encoded)


def run(script: str, timeout: float = 180.0) -> str:
    response = execute_python(script, timeout=timeout)
    if response.get("status") != "ok":
        raise RuntimeError(
            "execute_python failed (%s): %s" % (response.get("code"), response.get("error"))
        )
    return str(response.get("output", ""))


def api(expression: str, imports: str = ""):
    names = imports or expression.split("(", 1)[0].strip()
    out = run("from ai_companion.api import %s\nprint(%s)\n" % (names, expression)).strip()
    return json.loads(out.splitlines()[-1]) if out else None


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(run(sys.argv[-1]))
    else:
        print(run("print('connected')"))
