"""Exercise the contention evidence wrapper with the actual Release binary."""

import os
import pathlib
import subprocess
import sys
import tempfile


def main() -> None:
    runner, build_dir = sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="forgekv-contention-") as directory:
        result = subprocess.run(
            ["/bin/sh", runner],
            env={
                **os.environ,
                "FORGEKV_BENCH_BUILD_DIR": build_dir,
                "FORGEKV_BENCH_OUTPUT_DIR": directory,
                "FORGEKV_BENCH_THREADS": "1",
                "FORGEKV_BENCH_OPERATIONS": "1",
                "FORGEKV_BENCH_KEYS": "2",
                "FORGEKV_BENCH_REPETITIONS": "1",
                "FORGEKV_BENCH_SHARDS": "1",
            },
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            raise SystemExit(f"contention runner failed: {result.stdout}{result.stderr}")

        evidence_files = list(pathlib.Path(directory).iterdir())
        if len(evidence_files) != 1 or not evidence_files[0].is_file():
            raise SystemExit(f"expected one published evidence file, found {evidence_files}")
        evidence = evidence_files[0]
        if evidence.suffix != ".csv" or pathlib.Path(result.stdout.strip()) != evidence:
            raise SystemExit(f"runner reported an unexpected evidence path: {result.stdout!r}")


if __name__ == "__main__":
    main()
