#!/usr/bin/env python3
"""Exercise ForgeKV connection saturation with partial-frame slow clients on Linux."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import time
from typing import BinaryIO


POLY = 0x82F63B78
HEADER_SIZE = 40
MAX_REQUEST_ID = (1 << 64) - 1
REQUIRED_RESOURCE_FIELDS = frozenset({"VmRSS", "VmHWM", "VmPeak", "Threads"})


def crc32c(data: bytes) -> int:
    value = 0xFFFFFFFF
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (POLY if value & 1 else 0)
    return (~value) & 0xFFFFFFFF


def ping_frame(request_id: int) -> bytes:
    if not 1 <= request_id <= MAX_REQUEST_ID:
        raise ValueError("request id must be a nonzero uint64")
    header = bytearray(HEADER_SIZE)
    header[0:4] = b"FKVP"
    struct.pack_into(">HHBBHHHQII", header, 4, 1, HEADER_SIZE, 1, 7, 0, 0, 0,
                     request_id, 0, 0)
    struct.pack_into(">I", header, 32, crc32c(header[:32]))
    struct.pack_into(">I", header, 36, crc32c(b""))
    return bytes(header)


def recv_exact(connection: socket.socket, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = connection.recv(size - len(chunks))
        if not chunk:
            break
        chunks.extend(chunk)
    return bytes(chunks)


def valid_ping_header(header: bytes, request_id: int) -> bool:
    if len(header) != HEADER_SIZE or header[:4] != b"FKVP":
        return False
    version, header_size, kind, opcode, status, flags, reserved, request = (
        struct.unpack_from(">HHBBHHHQ", header, 4)
    )
    key_size, value_size, header_checksum, _ = struct.unpack_from(">IIII", header, 24)
    return (
        (version, header_size, kind, opcode, status, flags, reserved, request) ==
        (1, HEADER_SIZE, 2, 7, 0, 0, 0, request_id)
        and key_size == 0
        and value_size == 4
        and header_checksum == crc32c(header[:32])
    )


def valid_ping_payload(header: bytes, value: bytes) -> bool:
    payload_checksum = struct.unpack_from(">I", header, 36)[0]
    return value == b"PONG" and payload_checksum == crc32c(value)


def ping(host: str, port: int, request_id: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connection.settimeout(timeout)
            connection.sendall(ping_frame(request_id))
            header = recv_exact(connection, HEADER_SIZE)
            if not valid_ping_header(header, request_id):
                return False
            value = recv_exact(connection, 4)
            return valid_ping_payload(header, value)
    except (ConnectionError, OSError, socket.timeout):
        return False


def parse_proc_status(text: str) -> dict[str, int]:
    status: dict[str, int] = {}
    for line in text.splitlines():
        name, _, value = line.partition(":")
        if name in REQUIRED_RESOURCE_FIELDS:
            status[name] = int(value.strip().split()[0])
    missing = sorted(REQUIRED_RESOURCE_FIELDS - status.keys())
    if missing:
        raise ValueError(f"process status is missing required fields: {', '.join(missing)}")
    return status


def resources(pid: int) -> dict[str, int]:
    status = parse_proc_status(
        pathlib.Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    )
    status["open_fds"] = len(list(pathlib.Path(f"/proc/{pid}/fd").iterdir()))
    return status


def wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def wait_for_server(process: subprocess.Popen, host: str, port: int) -> None:
    def ready() -> bool:
        status = process.poll()
        if status is not None:
            raise RuntimeError(f"server exited during startup with status {status}")
        return ping(host, port, 1, 0.1)

    if not wait_until(ready, 5):
        raise RuntimeError("server did not become ready")


def reserve_port(host: str) -> int:
    last_error: OSError | None = None
    for family, socktype, protocol, _, address in socket.getaddrinfo(
        host, 0, type=socket.SOCK_STREAM
    ):
        try:
            with socket.socket(family, socktype, protocol) as probe:
                probe.bind(address)
                return int(probe.getsockname()[1])
        except OSError as error:
            last_error = error
    if last_error is not None:
        raise last_error
    raise OSError(f"host resolution returned no bindable addresses: {host}")


def git_metadata(root: pathlib.Path) -> tuple[str, bool]:
    if not (root / ".git").exists():
        return "unknown", True
    try:
        sha = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True,
            stderr=subprocess.DEVNULL).strip()
        dirty = bool(subprocess.check_output(
            ["git", "-C", str(root), "status", "--porcelain"], text=True,
            stderr=subprocess.DEVNULL).strip())
        return sha, dirty
    except (OSError, subprocess.CalledProcessError):
        return "unknown", True


def write_json_exclusive(path: pathlib.Path, value: object) -> None:
    """Atomically publish evidence without replacing an existing result."""
    temporary_path: pathlib.Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as output:
            temporary_path = pathlib.Path(output.name)
            json.dump(value, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.link(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def open_log_exclusive(path: pathlib.Path) -> BinaryIO:
    """Open the server log without replacing evidence from an earlier run."""
    try:
        return path.open("xb")
    except FileExistsError as error:
        raise SystemExit(f"refusing to overwrite {path}") from error


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", required=True, type=pathlib.Path)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--max-connections", type=int, default=32)
    parser.add_argument("--excess-connections", type=int, default=16)
    parser.add_argument("--io-timeout-ms", type=int, default=2000)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if os.uname().sysname != "Linux":
        raise SystemExit("overload scenario requires Linux /proc")
    if args.max_connections <= 0 or args.excess_connections <= 0 or args.io_timeout_ms <= 0:
        raise SystemExit("connection counts and timeout must be positive")
    if args.excess_connections > MAX_REQUEST_ID - 99:
        raise SystemExit("excess connection count exhausts request ids")
    if args.output.exists():
        raise SystemExit(f"refusing to overwrite {args.output}")
    server = args.server.absolute()
    if not server.is_file() or not os.access(server, os.X_OK):
        raise SystemExit(f"server is not executable: {args.server}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    log_path = args.output.with_suffix(".server.log")
    port = reserve_port(args.host)
    server_log = open_log_exclusive(log_path)
    data_directory: pathlib.Path | None = None
    process: subprocess.Popen[bytes] | None = None
    slow_clients: list[socket.socket] = []
    try:
        data_directory = pathlib.Path(tempfile.mkdtemp(prefix="forgekv-overload-"))
        command = [
            str(server), "--host", args.host, "--port", str(port), "--data",
            str(data_directory), "--workers", "4", "--queue-capacity", "16",
            "--max-connections", str(args.max_connections), "--io-timeout-ms",
            str(args.io_timeout_ms), "--durability", "none", "--no-background-compaction",
        ]
        process = subprocess.Popen(command, stdout=server_log, stderr=subprocess.STDOUT)
        wait_for_server(process, args.host, port)
        time.sleep(0.2)
        baseline = resources(process.pid)

        admission_deadline = time.monotonic() + 15
        while len(slow_clients) < args.max_connections:
            if time.monotonic() >= admission_deadline:
                raise RuntimeError(
                    f"only {len(slow_clients)} slow clients were admitted before timeout")
            connection: socket.socket | None = None
            try:
                connection = socket.create_connection((args.host, port), timeout=1)
                connection.settimeout(0.5)
                connection.sendall(b"F")  # Valid frame prefix, deliberately incomplete.
                target_threads = baseline["Threads"] + len(slow_clients) + 1
                if wait_until(lambda: resources(process.pid)["Threads"] >= target_threads, 0.5):
                    slow_clients.append(connection)
                    connection = None
                else:
                    time.sleep(0.02)
            except (ConnectionError, OSError, socket.timeout):
                time.sleep(0.02)
            finally:
                if connection is not None:
                    connection.close()

        expected_threads = baseline["Threads"] + args.max_connections
        wait_until(lambda: resources(process.pid)["Threads"] >= expected_threads, 2)
        saturated = resources(process.pid)

        rejected = 0
        unexpectedly_served = 0
        for request_id in range(100, 100 + args.excess_connections):
            if ping(args.host, port, request_id, 0.5):
                unexpectedly_served += 1
            else:
                rejected += 1

        during_excess = resources(process.pid)
        for connection in slow_clients:
            connection.close()
        slow_clients.clear()

        recovered = wait_until(lambda: ping(args.host, port, 10_000, 0.5), 5)
        wait_until(lambda: resources(process.pid)["Threads"] <= baseline["Threads"] + 2, 5)
        after_recovery = resources(process.pid)

        thread_bound = baseline["Threads"] + args.max_connections + 2
        fd_bound = baseline["open_fds"] + args.max_connections + 2
        checks = {
            "all_excess_connections_rejected": rejected == args.excess_connections,
            "no_excess_request_served": unexpectedly_served == 0,
            "threads_bounded": saturated["Threads"] <= thread_bound,
            "file_descriptors_bounded": saturated["open_fds"] <= fd_bound,
            "server_recovers_after_slow_clients_close": recovered,
            "threads_return_near_baseline": after_recovery["Threads"] <= baseline["Threads"] + 2,
            "file_descriptors_return_near_baseline":
                after_recovery["open_fds"] <= baseline["open_fds"] + 2,
        }
        project_root = pathlib.Path(__file__).resolve().parents[1]
        git_sha, working_tree_dirty = git_metadata(project_root)
        system = os.uname()
        result = {
            "captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "git_sha": git_sha,
            "working_tree_dirty": working_tree_dirty,
            "system": f"{system.sysname} {system.release} {system.machine}",
            "scenario": "partial-frame slow clients fill the connection limit; excess PINGs are rejected",
            "server": str(args.server),
            "server_pid": process.pid,
            "host": args.host,
            "port": port,
            "max_connections": args.max_connections,
            "excess_connections": args.excess_connections,
            "io_timeout_ms": args.io_timeout_ms,
            "resource_bounds": {"threads": thread_bound, "open_fds": fd_bound},
            "resources": {
                "baseline": baseline,
                "saturated": saturated,
                "after_excess_attempts": during_excess,
                "after_recovery": after_recovery,
            },
            "excess_results": {"rejected": rejected, "unexpectedly_served": unexpectedly_served},
            "checks": checks,
            "passed": all(checks.values()),
        }
        write_json_exclusive(args.output, result)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    finally:
        for connection in slow_clients:
            connection.close()
        if process is not None and process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        server_log.close()
        if data_directory is not None:
            shutil.rmtree(data_directory, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
