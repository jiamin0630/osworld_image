# OSWorld v2.2 Web Companion

Build an 80 GiB headless Ubuntu Server 22.04 image for the Web Companion.
The runner deploys websites on this machine and drives a separate desktop.
See the [build and launch guide](EXTERNAL_BUILD_GUIDE.md) for AWS and
generic provisioning. To build or publish the website containers separately,
see [Build and publish OSWorld Web website images](WEBSITE_IMAGES.md).

**Use an isolated network.** The OSWorld execution API on TCP 5000 has
no authentication. The benchmark user can administer the guest through
Docker and noninteractive sudo. Anyone who can reach the API can control
the machine. Allow only the trusted runner to reach that port. Give
desktops access only to the declared website ports. Keep IMDS disabled
and attach no instance role or cloud credentials to task machines.

## Public Web Companion AMI

| Region | AMI ID | OS | Root volume |
|---|---|---|---|
| `us-east-1` | `ami-0b31fb4ef96bb848f` | Ubuntu Server 22.04 (x86_64) | 80 GiB gp3, unencrypted |

To use this image without rebuilding, set `ami_id` and `region` in the
runner's Web Companion profile to the values above. The tested profile
uses `instance_type=m6i.large` and `volume_gib=80`. Restrict TCP 5000 to
the trusted runner, disable IMDS and attach no IAM instance role.

## Contents

| Component | Included software |
|---|---|
| Host | Ubuntu Server, Docker 29 with containerd, Compose and Buildx |
| Services | Pinned HTTP guest server and Python phase runtime |
| Upstream images | Node, nginx, PostgreSQL and ONLYOFFICE from Docker Hub |
| Local builds | Python, Workplace Python, Moodle and Playwright |
| Evaluators | Python 3.12, DreamSim CPU weights, Bubblewrap, Chromium, Darktable, GIMP, OCR, FFmpeg and Shotcut |

The builder pulls public upstream images by digest and builds four images
on the temporary VM. No registry login, private mirror, GitHub token or
second checkout is required for this cache. Website-specific images and
gated data can still require the runner's artifact relay and separate access.

The source checksums cover the Dockerfiles, package lists, upstream
references, expected upstream layers and test code. Each build records its
own image IDs, OCI config IDs and layer hashes in
`/opt/osworld/base-images.lock.json`. Rebuilding can change these values.
The runner looks up local tags including `osworld-web/<name>:20261219`.
These aliases indicate compatibility with that release. They do not assert
identical bytes to a separately published registry image.

## Image lifecycle

Packer starts an m6i.2xlarge in us-east-1 from Canonical Jammy
`ami-055190852d0d98467`. It uses temporary SSH access only during the
build. The seal step removes authorized keys and build access, resets
machine identity and removes host keys. Each clone generates new host keys.
The benchmark account has a locked password. The runner uses HTTP.

The default root volume is unencrypted gp3. Packer creates a private
candidate and records it in `manifest-web.json`. Verification checks the
source, root volume, encryption, visibility and state. It boots two
independent m6i.large clones without IMDS or outbound security group rules.
The first runs offline checks including Docker aliases, image layers,
PostgreSQL read/write, media tools and DreamSim inference. The second
checks for repeated machine IDs and SSH host keys.

A successful verification writes `cold-web.json` and `profile-web.json`.
The profile identifies a verified machine. Task scoring and AMI publication
are separate operations.

## Verification record (2026-12-19 UTC)

An unencrypted AWS build from the pinned Canonical source completed in
38 min 7 s, including snapshot creation. It used no registry credentials.
Both fresh m6i.large clones passed the key and account checks. Their
machine IDs and Ed25519 host keys differed. The first clone had 55.3 GiB
available and passed 15 offline checks, all eight local container probes,
PostgreSQL read/write, media exports and CPU DreamSim inference.

A separate fresh Jammy EC2 host completed the generic SSH installer,
including all eight image builds or pulls, and accepted the owner's key
as user after the temporary build account was retired. Docker 29.1.3 and
the HTTP server responded. Other cloud platforms were not tested.
