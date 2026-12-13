"""Exercise benchmark matrix scratch failures without starting a real server."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

RUNNER = Path(sys.argv.pop(1)).resolve()


class MatrixRunnerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="forgekv-matrix-test-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.scratch = root / "scratch"
        self.launched = root / "server-launched"
        scripts = root / "scripts"
        scripts.mkdir()
        self.runner = shutil.copy(RUNNER, scripts)
        build = root / "build"
        build.mkdir()
        (build / "CMakeCache.txt").write_text("CMAKE_BUILD_TYPE:STRING=Release\n")
        for program in ("server", "bench", "cli"):
            binary = build / f"forgekv-{program}"
            body = '#!/bin/sh\nexit 1\n'
            if program == "server":
                body = '#!/bin/sh\ntouch "$FORGEKV_TEST_LAUNCHED"\nexit 1\n'
            binary.write_text(body)
            binary.chmod(0o700)
        self.environment = {
            **os.environ,
            "TMPDIR": str(self.scratch),
            "FORGEKV_TEST_LAUNCHED": str(self.launched),
            "FORGEKV_BENCH_BUILD_DIR": str(build),
            "FORGEKV_BENCH_TRIALS": "1",
            "FORGEKV_BENCH_PORT": "17411",
            "FORGEKV_BENCH_SEED": "1",
            "FORGEKV_BENCH_RUN_ID": "smoke",
        }

    def test_missing_scratch_dir_prevents_server_launch(self):
        result = subprocess.run(
            ["sh", self.runner, "quick"], env=self.environment,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("unable to create temporary benchmark data directory", result.stderr)
        self.assertFalse(self.launched.exists())

    def test_sigterm_stops_the_run_and_cleans_scratch(self):
        self.scratch.mkdir()
        with subprocess.Popen(
            ["sh", self.runner, "quick"], env=self.environment,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ) as process:
            try:
                deadline = time.monotonic() + 10
                while not self.launched.exists():
                    self.assertIsNone(process.poll())
                    self.assertLess(time.monotonic(), deadline, "server stub did not launch")
                    time.sleep(0.02)
                process.terminate()
                self.assertEqual(process.wait(timeout=10), 143)
                self.assertEqual(list(self.scratch.iterdir()), [])
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    unittest.main()
