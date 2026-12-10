"""Verify benchmark provenance for source archives and Git worktrees."""

from pathlib import Path
import subprocess
import sys
import tempfile


def main() -> None:
    cmake, generator = sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="forgekv-metadata-") as directory:
        root = Path(directory)
        repository = root / "outer"
        subprocess.run(["git", "init", "--quiet", str(repository)], check=True)
        subprocess.run(
            [
                "git", "-C", str(repository),
                "-c", "user.name=ForgeKV Test",
                "-c", "user.email=forgekv@example.invalid",
                "-c", "core.hooksPath=/dev/null",
                "commit", "--quiet", "--allow-empty", "--no-gpg-sign", "-m", "Fixture",
            ],
            check=True,
        )
        revision = subprocess.check_output(
            ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True
        ).strip()
        archive = repository / "source-archive"
        archive.mkdir()
        worktree = root / "linked"
        subprocess.run(
            ["git", "-C", str(repository), "worktree", "add", "--quiet",
             "--detach", str(worktree), revision],
            check=True,
        )

        output = root / "build_metadata.hpp"
        for source, sha, dirty in ((archive, "unknown", 1), (worktree, revision, 0)):
            subprocess.run(
                [cmake, f"-DSOURCE_DIR={source}", f"-DOUTPUT_FILE={output}", "-P", generator],
                check=True,
            )
            lines = output.read_text(encoding="utf-8").splitlines()
            expected = [f'#define FORGEKV_GIT_SHA "{sha}"', f"#define FORGEKV_GIT_DIRTY {dirty}"]
            if lines[2:] != expected:
                raise AssertionError(f"Wrong metadata for {source.name}: {lines[2:]!r}")


if __name__ == "__main__":
    main()
