#!/usr/bin/env bash
# Run as root in the offline clone, inside a copy of the verified bundle.
set -euo pipefail
curl --noproxy '*' --fail --retry 36 --retry-all-errors --retry-delay 2 --max-time 5 \
  http://127.0.0.1:5000/platform
test ! -e /home/oswbuild/.ssh/authorized_keys
test ! -e /etc/sudoers.d/oswbuild
test ! -s /home/ubuntu/.ssh/authorized_keys
for i in $(seq 1 45); do
    if docker info >/dev/null 2>&1 && [ "$(timedatectl show -p NTPSynchronized --value)" = yes ]; then break; fi
    sleep 2
done
echo "Minimum free during build (MiB) $(cat /opt/osworld/build-min-free-mib)"
sha256sum -c docker.sha256
python3 -IB verify_web_companion_offline.py --section clone-offline \
  --lockfile /opt/osworld/base-images.lock.json --require-offline
python3 -IB docker/images.py --verify --lock /opt/osworld/base-images.lock.json
test "$(passwd -S user | cut -d' ' -f2)" = L
/usr/sbin/sshd -T | grep -x 'passwordauthentication no'
sha256sum /etc/ssh/ssh_host_ed25519_key.pub
bash verify_evaluators.sh
df -h /
sha256sum /opt/osworld/{docker-runtime,web-companion-base,web-companion-runtime}.json
pg=postgres:16.10-alpine
cid=$(docker run -d --network none --pull never -e POSTGRES_HOST_AUTH_METHOD=trust "$pg")
trap 'docker rm -fv "$cid" >/dev/null' EXIT
for i in $(seq 1 90);do if docker exec "$cid" pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1;then break;fi;sleep 1;done
docker exec "$cid" psql -U postgres -At -v ON_ERROR_STOP=1 -c "show server_version; create table probe(n int); insert into probe values(22);select n from probe;"
py=/opt/osworld/eval-venvs/dreamsim/bin/python
"$py" -IB -m venv smoke-venv
smoke-venv/bin/python -m pip --version
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 "$py" -IB - "$PWD/evaluator" /opt/osworld/eval-venvs/dreamsim/weights <<'PYTHON'
import sys
from pathlib import Path
from PIL import Image,ImageDraw
sys.path.insert(0,sys.argv[1])
from metric.dreamsim_metric import DreamSimDistance
m=DreamSimDistance(Path(sys.argv[2]))
a=Image.new("RGB",(1024,1024),"white")
b=a.copy()
ImageDraw.Draw(b).ellipse((200,200,800,800),fill="black")
same,different=m(a,a),m(a,b)
print("offline DreamSim",same,different)
assert same < 1e-4 < different
PYTHON
