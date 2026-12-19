#!/usr/bin/env bash
# Prepare and test local Web Companion base images.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }

TOOLS_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SPEC_DIR="${TOOLS_DIR}/web_companion_runtime"
L0_LOCK_HELPER="${SPEC_DIR}/l0_lock.py"
VERIFY_SCRIPT="${TOOLS_DIR}/verify_web_companion_offline.py"

BASE_RECEIPT="/opt/osworld/web-companion-base.json"
DOCKER_RECEIPT="/opt/osworld/docker-runtime.json"
RUNTIME_RECEIPT="/opt/osworld/web-companion-runtime.json"
DESKTOP_USER="user"

LOCKFILE="/opt/osworld/base-images.lock.json"
REGISTRY_OVERRIDE=""
MIN_FREE_GIB=40
test -f "$BASE_RECEIPT" || {
  echo "Missing $BASE_RECEIPT; run provision_web_companion_base.sh first" >&2
  exit 1
}
test -f "$DOCKER_RECEIPT" || { echo "Missing $DOCKER_RECEIPT" >&2; exit 1; }
test -f "$L0_LOCK_HELPER" || { echo "Missing $L0_LOCK_HELPER" >&2; exit 1; }
test -f "$VERIFY_SCRIPT" || { echo "Missing $VERIFY_SCRIPT" >&2; exit 1; }

exec > >(tee -a /var/log/osworld-web-companion-images-provision.log) 2>&1

python3 -IB "$TOOLS_DIR/docker/images.py" --lock "$LOCKFILE"
docker builder prune -af
python3 -IB "$L0_LOCK_HELPER" validate-lock --lockfile "$LOCKFILE" >/dev/null

echo "=== [3/4] Updating ${DOCKER_RECEIPT} and writing ${RUNTIME_RECEIPT} ==="
python3 -I -B - "$L0_LOCK_HELPER" "$LOCKFILE" "$REGISTRY_OVERRIDE" "$BASE_RECEIPT" "$DOCKER_RECEIPT" "$RUNTIME_RECEIPT" <<'PY'
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

helper_path = Path(sys.argv[1])
lock_path = Path(sys.argv[2])
reg_override = sys.argv[3]
base_receipt_path = Path(sys.argv[4])
docker_receipt_path = Path(sys.argv[5])
runtime_receipt_path = Path(sys.argv[6])

spec = importlib.util.spec_from_file_location("l0_lock", helper_path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

lock = mod.normalize_l0_lock(json.loads(lock_path.read_text(encoding="utf-8")))
base_receipt = json.loads(base_receipt_path.read_text(encoding="utf-8"))
docker_receipt = json.loads(docker_receipt_path.read_text(encoding="utf-8"))

images_spec = importlib.util.spec_from_file_location("images", helper_path.parent.parent / "docker/images.py")
images = importlib.util.module_from_spec(images_spec)
images_spec.loader.exec_module(images)

l0_summary = {}
for entry in lock["images"]:
    pull_ref = entry["canonical_tags"][0]
    insp = json.loads(subprocess.check_output(["docker", "image", "inspect", pull_ref], text=True))[0]
    ok, detail = mod.verify_inspected_image(entry, insp)
    if not ok:
        raise RuntimeError(detail)
    observed_cfg = images.config_id(insp)
    expected_cfg = str(entry.get("config_id") or "")
    if expected_cfg and observed_cfg != expected_cfg:
        raise RuntimeError(
            f"{entry['name']}: OCI manifest config_id mismatch: got {observed_cfg!r}, expected {expected_cfg!r}"
        )
    l0_summary[entry["name"]] = {
        "repository": entry["repository"],
        "tag": entry["tag"],
        "digest": entry["digest"],
        "config_id": observed_cfg or expected_cfg,
        "image_id": insp.get("Id"),
        "platform": entry["platform"],
        "diff_ids": entry["diff_ids"],
        "canonical_tags": entry["canonical_tags"],
        "size_bytes": insp.get("Size"),
    }

docker_receipt["l0_images"] = l0_summary
docker_receipt_path.write_text(
    json.dumps(docker_receipt, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
docker_receipt_sha = hashlib.sha256(docker_receipt_path.read_bytes()).hexdigest()

stat = os.statvfs("/")
payload = {
    "schema": "osworld-web-companion-runtime-v1",
    "phase_server_python": base_receipt["phase_server_python"],
    "osworld_server_commit": base_receipt["osworld_server_commit"],
    "osworld_server_main_sha256": base_receipt["osworld_server_main_sha256"],
    "base_receipt": str(base_receipt_path),
    "base_receipt_sha256": hashlib.sha256(base_receipt_path.read_bytes()).hexdigest(),
    "docker_runtime_receipt": str(docker_receipt_path),
    "docker_runtime_receipt_sha256": docker_receipt_sha,
    "l0_images": l0_summary,
    "root_fs_gib": {
        "total": round((stat.f_blocks * stat.f_frsize) / (1024**3), 2),
        "used": round(((stat.f_blocks - stat.f_bfree) * stat.f_frsize) / (1024**3), 2),
        "avail": round((stat.f_bavail * stat.f_frsize) / (1024**3), 2),
    },
}
runtime_receipt_path.write_text(
    json.dumps(payload, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
print(runtime_receipt_path.read_text(encoding="utf-8"))
PY
chmod 0644 "$DOCKER_RECEIPT" "$RUNTIME_RECEIPT"

echo "=== [4/4] Running full Web Companion V2 self-verification matrix ==="
python3 -I -B "$VERIFY_SCRIPT" \
  --section all \
  --spec-dir "$SPEC_DIR" \
  --lockfile "$LOCKFILE" \
  --registry-override "$REGISTRY_OVERRIDE" \
  --user "$DESKTOP_USER" \
  --min-free-gib "$MIN_FREE_GIB"

df -h /
echo "Web Companion local images verified"
