"""Stage only verified Docker inputs on a disposable Linux Docker 29 host."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from build import inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        for src, name in inputs():
            if name.startswith("docker/") or name == "docker.sha256":
                dst = Path(temp, name)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        cmd = [
            sys.executable,
            "-IB",
            str(Path(temp, "docker/images.py")),
            "--lock",
            "local-images.json",
        ]
        if args.verify:
            cmd.append("--verify")
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
