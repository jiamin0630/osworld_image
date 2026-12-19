#!/bin/bash
set -euo pipefail
cd /tmp/web-companion-stage
for home in /home/user /home/ubuntu /home/oswbuild /root; do
    rm -f "$home"/.ssh/authorized_keys{,2} "$home/.bash_history"
    test ! -e "$home/.aws"
    test ! -e "$home/.docker/config.json"
done
test ! -e /etc/sudoers.d/oswbuild
rm -rf /var/lib/cloud /home/oswbuild/.ansible
install -d -m 0700 /opt/osworld/cold
cp -r cold.sh verify_evaluators.sh verify_web_companion_offline.py docker docker.sha256 web_companion_runtime evaluator /opt/osworld/cold/
