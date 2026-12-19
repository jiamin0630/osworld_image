# Build and launch a Web Companion

## Controller

Use Linux, Python 3.12, GNU Make, OpenSSH and Packer 1.12. Run the
commands from this directory. The guest downloads public inputs from
Ubuntu, Debian, Docker Hub, Microsoft Container Registry, GitHub, PyPI,
PyTorch, Playwright and the Snap Store. The pinned Jammy snapshot and
Shotcut revision 2364 must still be available.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make test
```

## AWS

Use an AWS profile with permission to manage temporary EC2 instances,
key pairs, security groups, images and snapshots. Choose a public subnet
in us-east-1 with internet access. The controller must reach TCP 22 on
the builder and TCP 5000 on the two test instances directly.

```bash
export AWS_DEFAULT_REGION=us-east-1
export AWS_SUBNET_ID=subnet-REPLACE
export BUILDER_CIDR=192.0.2.1/32  # replace with your controller's public IPv4 /32
make init
make check
make aws-web
```

`PKR_VAR_encrypt_volume` defaults to `false`. Set it to `true` for
encrypted private builds. If the region enforces EBS encryption, the
default build cannot produce an unencrypted snapshot. Verification fails
on an encryption mismatch. The builder never changes regional settings
or grants launch permissions.

Run `make verify-web` to retest the latest private candidate in
`manifest-web.json`. Use the generated `profile-web.json` with the
runner's `--companion_profile` option. The consumer needs access to the
AMI in the selected region. A published AMI ID can also be used with
the matching validated release profile.

## Network and publication

Before launching, restrict ingress to the trusted controller on TCP 5000
and declared peer ports from the desktop security group. Never expose
TCP 5000 to the internet or to untrusted guests. Disable instance metadata,
omit instance roles and deny general outbound traffic. The runner uses the
HTTP guest API. The AWS image has no baked SSH login key or shared login
password. Cloud-init is removed, so choosing a launch key pair will not
install it. The profile's ssh_user field identifies the benchmark account.

Before distribution, verify snapshot encryption and account sharing
settings, test launch from a separate account, and review
[AWS shared AMI guidance](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/building-shared-amis.html).
Check redistribution terms, notices and source availability for each
bundled version, including [ONLYOFFICE](https://github.com/ONLYOFFICE/DocumentServer),
[Shotcut](https://www.shotcut.org/FAQ/) and the
[DreamSim](https://github.com/ssundaram21/dreamsim) models and dependencies.
Code licenses alone do not establish permission for every model weight.
Keep the candidate private until release review is complete.

## Docker cache only

On a disposable Linux amd64 Docker 29 host with the containerd image
store, default Buildx driver and root access to ctr, run `make docker-build`
then `make docker-test`. These commands write `local-images.json` and set
local tags. Use a fresh host to test without cached layers. The AMI builder
runs the same checks and prunes its own build cache.

The four upstream images have explicit digest and root filesystem pins.
The local builds use checked-in Dockerfiles and Python version locks.
The container APT repositories can change. Compare functional probes and
receipts across builds rather than expecting identical local image IDs.

## Generic Ubuntu Server

Use a **disposable** cloud-init Jammy amd64 VM with an 80 GiB or larger
root disk, DHCP, systemd, AWS-compatible time service and a key-only
ubuntu account with passwordless sudo. This changes networking, removes
cloud-init, moves the ubuntu UID and ends its sessions. Restrict ingress
before starting. The operator key remains on this host for direct use.

```bash
export WEB_HOST=host.example.org
export WEB_SSH_KEY=/absolute/path/to/your/key
make generic-web
```

Reconnect as `user` with the original key. This path installs a live
machine and skips AWS sealing and snapshot creation. Do not distribute a
snapshot of this host. Use `python generic_build.py --check --host
host.example.org --key /absolute/path/to/your/key` for packaging and syntax
checks without connecting.
