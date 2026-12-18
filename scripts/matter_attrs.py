#!/usr/bin/env python3
"""Read Matter node diagnostics from the core-matter-server WebSocket.

Home Assistant's Matter integration exposes none of these as entities or state
attributes; the values live in Matter clusters that only the matter-server
WebSocket can read:

  0/51/1   RebootCount            (endpoint 0, General Diagnostics cluster 0x33)
  0/51/2   UpTime (seconds)
  0/51/3   TotalOperationalHours
  0/51/4   BootReason
  0/40/10  SoftwareVersionString
  0/40/3   ProductName            (Basic Information cluster 0x28)

Usage:
  python3 scripts/matter_attrs.py                  # every node the server knows
  python3 scripts/matter_attrs.py 13 14 15         # chosen node ids
  python3 scripts/matter_attrs.py -p 0/51/2 14     # arbitrary attribute path(s)
  python3 scripts/matter_attrs.py --json 13
  MATTER_WS_HOST=192.168.1.10 python3 scripts/matter_attrs.py 13

Options:
  nodes                  Matter node ids to query (default: every node known
                         to the server)
  -p, --path PATH        Attribute path to read; repeatable (default: the six
                         paths listed above)
  --host HOST            matter-server host (default: $MATTER_WS_HOST or
                         core-matter-server)
  --port PORT            matter-server port (default: $MATTER_WS_PORT or 5580)
  --timeout SECONDS      socket timeout per request (default: 20)
  --json                 machine-readable output
  -h, --help             show this help

Environment:
  MATTER_WS_HOST         initial value for --host
  MATTER_WS_PORT         initial value for --port

Notes:
  - Read-only: sends start_listening and read_attribute only, never writes to
    the server, and needs no credentials or Home Assistant API access.
  - Must reach the matter-server WebSocket. From an add-on on the Supervisor
    network the default core-matter-server:5580 works; from a laptop the port
    needs to be exposed and --host/--port set.
  - read_attribute polls the device. If a read fails or times out, the cached
    subscription value from start_listening is used when available and marked
    "cached" in the text output (and in cached_paths in JSON). Boot timestamps
    are approximate within the device's reporting interval.
"""

import argparse
import base64
import datetime
import json
import os
import socket
import struct
import sys

DEFAULT_HOST = os.environ.get("MATTER_WS_HOST", "core-matter-server")
DEFAULT_PORT = int(os.environ.get("MATTER_WS_PORT", "5580"))
WS_PATH = "/ws"

PATHS = ["0/51/1", "0/51/2", "0/51/3", "0/51/4", "0/40/10", "0/40/3"]
STANDARD_PATHS = tuple(PATHS)
BOOT_REASONS = {
    0: "unspecified",
    1: "power-on",
    2: "brownout",
    3: "sw-watchdog",
    4: "sw-update",
    5: "sw-reset",
    6: "hw-watchdog",
}


class WS:
    def __init__(self, host, port, path, timeout=20):
        self.s = socket.create_connection((host, port), timeout=timeout)
        self.s.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.s.recv(4096)
            if not chunk:
                raise EOFError("websocket handshake failed")
            buf += chunk
        if b" 101 " not in buf.split(b"\r\n", 1)[0]:
            raise RuntimeError("websocket upgrade refused: " + buf.split(b"\r\n", 1)[0].decode("latin1"))
        self.mid = 0

    def _send_frame(self, payload):
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        n = len(payload)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        self.s.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _read(self, n):
        out = b""
        while len(out) < n:
            chunk = self.s.recv(n - len(out))
            if not chunk:
                raise EOFError("connection closed")
            out += chunk
        return out

    def _recv_frame(self):
        chunks = []
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            masked, ln = b2 & 0x80, b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if masked else None
            data = self._read(ln)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 8:
                raise EOFError("server closed connection")
            if op == 9:  # ping
                continue
            chunks.append(data)
            if fin:
                return json.loads(b"".join(chunks))

    def request(self, command, args):
        self.mid += 1
        mid = str(self.mid)
        self._send_frame(json.dumps({"message_id": mid, "command": command, "args": args}).encode())
        while True:
            msg = self._recv_frame()
            if str(msg.get("message_id")) == mid:
                return msg

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def fmt_uptime(secs):
    if not isinstance(secs, (int, float)):
        return "-"
    secs = int(secs)
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m"


def boot_time(secs, now):
    if not isinstance(secs, (int, float)):
        return "-"
    t = now - datetime.timedelta(seconds=int(secs))
    return t.strftime("%Y-%m-%d %H:%M:%SZ")


def extract_value(response, path):
    """Extract one attribute value from a read_attribute response."""
    result = response.get("result")
    if isinstance(result, dict):
        if path in result:
            return result[path]
        return next(iter(result.values()), None)
    return result


def read_node(ws, node_id, paths, cached, available):
    values = {}
    cached_paths = []

    def use_cache(path, missing):
        if path in cached:
            values[path] = cached[path]
            cached_paths.append(path)
        else:
            values[path] = missing

    if available is False:
        for path in paths:
            use_cache(path, "-")
        return {"node_id": node_id, "available": False, "values": values, "cached_paths": cached_paths}

    for index, path in enumerate(paths):
        try:
            response = ws.request("read_attribute", {"node_id": node_id, "attribute_path": path})
        except (socket.timeout, TimeoutError):
            # One unresponsive read usually means the node is asleep or offline.
            # Fall back to cached reports for the rest rather than waiting out
            # a full timeout for every remaining path.
            for rest in paths[index:]:
                use_cache(rest, "timeout")
            break
        if response.get("error_code") is not None or response.get("error"):
            use_cache(path, "ERR")
        else:
            values[path] = extract_value(response, path)
    return {"node_id": node_id, "available": True, "values": values, "cached_paths": cached_paths}


def main():
    ap = argparse.ArgumentParser(
        description="Read Matter node diagnostics from the core-matter-server WebSocket.",
    )
    ap.add_argument("nodes", nargs="*", type=int, help="Matter node ids (default: every known node)")
    ap.add_argument("-p", "--path", action="append", default=[], help="attribute path to read, repeatable")
    ap.add_argument("--host", default=DEFAULT_HOST, help=f"matter-server host (default: {DEFAULT_HOST})")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"matter-server port (default: {DEFAULT_PORT})")
    ap.add_argument("--timeout", type=int, default=20, help="socket timeout in seconds (default: 20)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    if args.timeout <= 0:
        ap.error("--timeout must be positive")
    paths = args.path or PATHS

    try:
        ws = WS(args.host, args.port, WS_PATH, timeout=args.timeout)
    except (OSError, EOFError, RuntimeError) as exc:
        print(f"error: cannot reach matter-server at {args.host}:{args.port}{WS_PATH}: {exc}", file=sys.stderr)
        return 1

    try:
        start = ws.request("start_listening", {})
        if start.get("error_code") is not None or start.get("error"):
            print(f"error: matter-server rejected start_listening: {start.get('error') or start.get('error_code')}", file=sys.stderr)
            return 1

        cache = {}
        availability = {}
        known = []
        for node in start.get("result") or []:
            if isinstance(node, dict) and "node_id" in node:
                node_id = node["node_id"]
                cache[node_id] = node.get("attributes") or {}
                availability[node_id] = node.get("available") is not False
                known.append(node_id)

        node_ids = args.nodes or sorted(known)
        known_set = set(known)
        now = datetime.datetime.now(datetime.timezone.utc)
        results = []
        for node_id in node_ids:
            if node_id not in known_set:
                results.append({
                    "node_id": node_id,
                    "available": False,
                    "values": {},
                    "cached_paths": [],
                    "error": "node not known to matter-server",
                })
                continue
            results.append(
                read_node(ws, node_id, paths, cache.get(node_id, {}), availability.get(node_id, True))
            )
    except (OSError, EOFError, socket.timeout, TimeoutError) as exc:
        print(f"error: matter-server connection failed during query: {exc}", file=sys.stderr)
        return 1
    finally:
        ws.close()

    if args.json:
        print(json.dumps({"utc_now": now.isoformat(), "nodes": results}, indent=2))
        return 0

    print(f"now {now.strftime('%Y-%m-%d %H:%M:%SZ')}")
    if not results:
        print("no nodes known to matter-server")
        return 0
    for result in results:
        v = result["values"]
        if result.get("error"):
            print(f"node {result['node_id']:>3}  {result['error']}")
            continue
        reboot = v.get("0/51/1")
        uptime = v.get("0/51/2")
        reason = v.get("0/51/4")
        reason_txt = BOOT_REASONS.get(reason, str(reason)) if reason is not None else "-"
        extra = [
            f"{p}={v[p]}"
            for p in paths
            if p not in ("0/51/1", "0/51/2", "0/51/3", "0/51/4", "0/40/10", "0/40/3")
        ]
        cached = [p for p in result["cached_paths"] if p in paths]
        status_parts = []
        if not result["available"]:
            status_parts.append("unavailable")
        if cached:
            status_parts.append("cached: " + ",".join(cached))
        status = ("  [" + "; ".join(status_parts) + "]") if status_parts else ""
        print(
            f"node {result['node_id']:>3}  {str(v.get('0/40/3', '-')):<18} fw {str(v.get('0/40/10', '-')):<8} "
            f"reboots {str(reboot):<5} uptime {fmt_uptime(uptime):<8} booted {boot_time(uptime, now)}  "
            f"reason {reason_txt:<12} op_hours {v.get('0/51/3', '-')}"
            + (("  " + " ".join(extra)) if extra else "")
            + status
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
