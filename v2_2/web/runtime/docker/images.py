"""Prepare and exercise the eight linux/amd64 Web Companion images."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources.lock.json"
PROBES = {
    "python-base": [
        "sh",
        "-ec",
        "python -V | grep '^Python 3.12.'; uv -V | grep '0.12.1'",
    ],
    "node-base": [
        "node",
        "-e",
        "if (process.versions.node.split('.')[0] !== '22') process.exit(1)",
    ],
    "nginx-base": ["nginx", "-t"],
    "postgres": ["postgres", "--version"],
    "onlyoffice": ["test", "-d", "/var/www/onlyoffice/documentserver"],
    "moodle-base": [
        "sh",
        "-ec",
        "php -m | grep -x pgsql; python -c 'import fastapi, pptx, openpyxl, scipy'",
    ],
    "workplace-python-base": [
        "python",
        "-c",
        "import fastapi; assert fastapi.__version__ == '0.116.1'",
    ],
    "playwright-base": [
        "python3",
        "-c",
        "import aiohttp, playwright; from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); b.close(); p.stop()",
    ],
}


def run(*args):
    print("+", *args, flush=True)
    subprocess.run(args, check=True)


def inspect(tag):
    return json.loads(subprocess.check_output(["docker", "image", "inspect", tag]))[0]


def config_id(image):
    # Docker 29's containerd store exposes an index or manifest as image ID.
    digest = image["Id"]
    for _ in range(2):
        obj = json.loads(
            subprocess.check_output(["ctr", "-n", "moby", "content", "get", digest])
        )
        if "config" in obj:
            return obj["config"]["digest"]
        (digest,) = [
            m["digest"]
            for m in obj["manifests"]
            if m["platform"]["os"] == "linux"
            and m["platform"]["architecture"] == "amd64"
        ]
    raise ValueError("No native OCI manifest")


def check(name, spec):
    tag = spec["tags"][0]
    image = inspect(tag)
    layers = image["RootFS"]["Layers"]
    if (image["Os"], image["Architecture"]) != ("linux", "amd64"):
        raise ValueError(f"Incorrect platform for {name}")
    if "upstream" in spec and layers != spec["diff_ids"]:
        raise ValueError(f"Upstream layers changed for {name}")
    for alias in spec["tags"][1:]:
        if inspect(alias)["Id"] != image["Id"]:
            raise ValueError(f"Incorrect local alias {alias}")
    cmd, *args = PROBES[name]
    run(
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--pull=never",
        "--entrypoint",
        cmd,
        tag,
        *args,
    )
    return dict(
        name=name,
        repository="osworld-web/" + name,
        tag="v1",
        canonical_tags=spec["tags"],
        digest=image["Id"],
        config_id=config_id(image),
        diff_ids=layers,
        platform="linux/amd64",
    )


def build(name, spec):
    tag = spec["tags"][0]
    if "upstream" in spec:
        ref = spec["upstream"]
        ref = ref.split(":")[0] + "@" + ref.split("@")[1]
        run("docker", "pull", "--platform=linux/amd64", ref)
        run("docker", "tag", inspect(ref)["Id"], tag)
    else:
        run(
            "docker",
            "buildx",
            "build",
            "--builder",
            "default",
            "--load",
            "--provenance=false",
            "--platform=linux/amd64",
            "-t",
            tag,
            str(ROOT / name),
        )
    for alias in spec["tags"][1:]:
        run("docker", "tag", tag, alias)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--lock", type=Path, required=True)
    args = parser.parse_args()
    sources = json.loads(SOURCES.read_text())
    if sources.keys() != PROBES.keys():
        raise ValueError("Source and probe lists differ")
    result = dict(
        schema_version=1,
        images=[],
        inputs=hashlib.sha256((ROOT.parent / "docker.sha256").read_bytes()).hexdigest(),
    )
    for name in PROBES:
        if not args.verify:
            build(name, sources[name])
        result["images"].append(check(name, sources[name]))
    if args.verify:
        if result != json.loads(args.lock.read_text()):
            raise ValueError("Docker inputs, image identity, aliases or layers changed")
    else:
        args.lock.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
