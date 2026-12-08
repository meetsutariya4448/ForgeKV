"""Verify that supervisors can read the startup banner while the server runs."""

import re
import select
import subprocess
import sys
import tempfile


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="forgekv-startup-") as database:
        with subprocess.Popen(
            [sys.argv[1], "--host", "127.0.0.1", "--port", "0", "--data", database],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as server:
            try:
                readable, _, _ = select.select([server.stdout], [], [], 10)
                if not readable:
                    raise AssertionError("server did not publish its startup banner")
                banner = server.stdout.readline()
                match = re.match(rb"ForgeKV listening on 127\.0\.0\.1:(\d+) using ", banner)
                if not match or not 1 <= int(match[1]) <= 65535:
                    raise AssertionError(f"server did not report an assigned port: {banner!r}")
                if server.poll() is not None:
                    raise AssertionError("server exited before shutdown")
                ping = subprocess.run(
                    [sys.argv[2], "127.0.0.1", match[1].decode("ascii"), "PING"],
                    capture_output=True,
                    timeout=5,
                )
                if ping.returncode != 0 or ping.stdout != b"PONG\n":
                    raise AssertionError(
                        f"CLI could not ping the advertised port: {ping.stdout!r} {ping.stderr!r}"
                    )
                server.terminate()
                _, error = server.communicate(timeout=5)
                if server.returncode != 0:
                    raise AssertionError(f"server failed to shut down: {error!r}")
            finally:
                if server.poll() is None:
                    server.kill()
                    server.communicate()


if __name__ == "__main__":
    main()
