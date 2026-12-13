#!/usr/bin/env python3
"""Focused protocol-validation tests for the overload scenario probe."""

from __future__ import annotations

import importlib.util
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "run-overload-scenario.py"
sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("overload_scenario", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
SCENARIO = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCENARIO)


def ping_response(request_id: int) -> tuple[bytes, bytes]:
    value = b"PONG"
    header = bytearray(SCENARIO.HEADER_SIZE)
    header[:4] = b"FKVP"
    struct.pack_into(">HHBBHHHQII", header, 4, 1, SCENARIO.HEADER_SIZE, 2, 7, 0, 0,
                     0, request_id, 0, len(value))
    struct.pack_into(">I", header, 32, SCENARIO.crc32c(header[:32]))
    struct.pack_into(">I", header, 36, SCENARIO.crc32c(value))
    return bytes(header), value


class PingValidationTest(unittest.TestCase):
    def test_rejects_request_ids_outside_protocol_range(self) -> None:
        for request_id in (-1, 0, SCENARIO.MAX_REQUEST_ID + 1):
            with self.subTest(request_id=request_id):
                with self.assertRaisesRegex(ValueError, "nonzero uint64"):
                    SCENARIO.ping_frame(request_id)

    def test_accepts_valid_ping_response(self) -> None:
        header, value = ping_response(42)
        self.assertTrue(SCENARIO.valid_ping_header(header, 42))
        self.assertTrue(SCENARIO.valid_ping_payload(header, value))

    def test_rejects_corrupt_header_checksum(self) -> None:
        header, _ = ping_response(42)
        corrupted = bytearray(header)
        corrupted[32] ^= 0x01
        self.assertFalse(SCENARIO.valid_ping_header(bytes(corrupted), 42))

    def test_rejects_unsupported_flags_and_payload_sizes(self) -> None:
        header, _ = ping_response(42)
        for offset in (12, 28):
            corrupted = bytearray(header)
            corrupted[offset + 1] = 1
            struct.pack_into(">I", corrupted, 32, SCENARIO.crc32c(corrupted[:32]))
            self.assertFalse(SCENARIO.valid_ping_header(bytes(corrupted), 42))

    def test_rejects_corrupt_payload_checksum(self) -> None:
        header, value = ping_response(42)
        corrupted = bytearray(header)
        corrupted[39] ^= 0x01
        self.assertFalse(SCENARIO.valid_ping_payload(bytes(corrupted), value))


class GitMetadataTest(unittest.TestCase):
    def test_nested_archive_ignores_enclosing_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            parent = pathlib.Path(directory)
            subprocess.run(["git", "init", "--quiet", str(parent)], check=True)
            subprocess.run(
                ["git", "-C", str(parent), "-c", "user.name=Test",
                 "-c", "user.email=test@example.test", "commit", "--quiet",
                 "--allow-empty", "-m", "Parent repository"],
                check=True,
            )
            archive = parent / "forgekv-archive"
            archive.mkdir()

            self.assertEqual(SCENARIO.git_metadata(archive), ("unknown", True))
            self.assertNotEqual(SCENARIO.git_metadata(parent)[0], "unknown")


class ServerLaunchTest(unittest.TestCase):
    def test_exited_server_reports_status_without_probing(self) -> None:
        with patch.object(SCENARIO, "ping") as ping:
            process = Mock(spec=subprocess.Popen)
            process.poll.return_value = 17
            with self.assertRaisesRegex(RuntimeError, "exited during startup with status 17"):
                SCENARIO.wait_for_server(process, "127.0.0.1", 17400)
            ping.assert_not_called()

    def test_bare_server_name_launches_the_verified_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            server = root / "local-server"
            server.touch(mode=0o700)
            previous_directory = pathlib.Path.cwd()
            try:
                os.chdir(root)
                argv = ["run-overload-scenario.py", "--server", server.name,
                        "--output", "result.json"]
                with (
                    patch.object(sys, "argv", argv),
                    patch.object(SCENARIO.os, "uname") as uname,
                    patch.object(SCENARIO, "reserve_port", return_value=17400),
                    patch.object(SCENARIO.subprocess, "Popen",
                                 side_effect=OSError("simulated launch failure")) as launch,
                ):
                    uname.return_value.sysname = "Linux"
                    with self.assertRaisesRegex(OSError, "simulated launch failure"):
                        SCENARIO.main()
                    self.assertEqual(launch.call_args.args[0][0], str(root.resolve() / server.name))
            finally:
                os.chdir(previous_directory)


class OutputSafetyTest(unittest.TestCase):
    def test_server_log_collision_is_reported_without_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = pathlib.Path(directory) / "result.server.log"
            log_path.write_bytes(b"earlier evidence\n")

            with self.assertRaisesRegex(SystemExit, "refusing to overwrite"):
                SCENARIO.open_log_exclusive(log_path)

            self.assertEqual(log_path.read_bytes(), b"earlier evidence\n")

    def test_result_writer_never_replaces_existing_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = pathlib.Path(directory) / "result.json"
            SCENARIO.write_json_exclusive(output, {"passed": True})
            original = output.read_text(encoding="utf-8")

            with self.assertRaises(FileExistsError):
                SCENARIO.write_json_exclusive(output, {"passed": False})

            self.assertEqual(output.read_text(encoding="utf-8"), original)

    def test_serialization_failure_leaves_no_partial_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            output = root / "result.json"

            with self.assertRaises(TypeError):
                SCENARIO.write_json_exclusive(output, {"unsupported": {1, 2}})

            self.assertFalse(output.exists())
            self.assertEqual(list(root.glob(".result.json.*.tmp")), [])


class PortReservationTest(unittest.TestCase):
    def test_reserves_ipv4_loopback_port(self) -> None:
        port = SCENARIO.reserve_port("127.0.0.1")
        self.assertGreater(port, 0)
        self.assertLessEqual(port, 65535)

    def test_reserves_ipv6_loopback_port_when_available(self) -> None:
        try:
            port = SCENARIO.reserve_port("::1")
        except OSError as error:
            self.skipTest(f"IPv6 loopback is unavailable: {error}")
        self.assertGreater(port, 0)
        self.assertLessEqual(port, 65535)


class ResourceParsingTest(unittest.TestCase):
    def test_requires_complete_process_resource_metrics(self) -> None:
        status = "VmPeak:\t100 kB\nVmHWM:\t80 kB\nVmRSS:\t60 kB\nThreads:\t4\n"
        self.assertEqual(
            SCENARIO.parse_proc_status(status),
            {"VmPeak": 100, "VmHWM": 80, "VmRSS": 60, "Threads": 4},
        )

        with self.assertRaisesRegex(ValueError, "missing required fields: VmHWM"):
            SCENARIO.parse_proc_status("VmPeak: 100 kB\nVmRSS: 60 kB\nThreads: 4\n")

if __name__ == "__main__":
    unittest.main()
