# Build and publish OSWorld Web website images

Use this guide to build the Docker images that serve OSWorld websites and
optionally publish them to your own GitHub Container Registry (GHCR)
namespace. You can build on a Linux workstation without AWS credentials,
a running Web Companion, or access to an existing OSWorld registry.

The [Web Companion build guide](EXTERNAL_BUILD_GUIDE.md) covers the VM that
runs these containers. If you already have a compatible VM, you can use a
new website release without rebuilding the VM.

| Goal | Steps |
| --- | --- |
| Try one site locally | Follow sections 1 and 2. |
| Build the full set locally | Continue through section 3. |
| Host a release for other users | Complete sections 1, 3, 4 and 5. |
| Use a published release | Start at section 5 with the publisher's release manifest. |

## 1. Get the website sources

Use a Linux amd64 machine with Git, Python 3.12+, Docker Engine and Buildx.
Use the default local Docker builder. Allow space for large images such as
GitLab and ONLYOFFICE. A cold build needs outbound access to upstream
registries and package servers.

The website build scripts live in [OSWorld-web](https://github.com/Task-Web/OSWorld-web).
The commands below pin a [V2.2 source snapshot](https://github.com/Task-Web/OSWorld-web/tree/1dcc6b45649ed0f3e831a9550c6afb910a1e94fc/v2_2)
with 70 release images. Run the remaining commands in Bash from its
`v2_2` directory. No submodules are required.

```bash
git clone --filter=blob:none --no-checkout https://github.com/Task-Web/OSWorld-web.git
cd OSWorld-web
git fetch origin refs/pull/9/head
git switch --detach 1dcc6b45649ed0f3e831a9550c6afb910a1e94fc
cd v2_2
python3 scripts/build_web.py --all --dry-run
```

The preview lists build dependencies as well as release images. It does
not download data, run Docker or upload anything.

## 2. Try a local build

MailHub's frontend is a small example that needs no gated data or GHCR
login. Use the component name from the first column of `--list`.

```bash
python3 scripts/build_web.py --list
python3 scripts/build_web.py mailhub-frontend
docker image inspect osworld-web-local/mailhub-frontend:dev \
  --format '{{.Os}}/{{.Architecture}} {{.Id}}'
```

Expect `linux/amd64` and an image ID. The image stays in the build
machine's Docker store. A separate Web Companion cannot pull it from
that store. For a complete site, the task supplies the other services,
routing and initial data.

## 3. Prepare a full release

Request access to the [gated build inputs](https://huggingface.co/datasets/xlangai/osworld_v2_2_assets_gated).
Use the approved account in the same Python environment as the builder.
Missing input archives can require up to 2.26 GB of downloads, in addition
to Docker layers.

```bash
python3 -m venv "$HOME/.venvs/osworld-web"
source "$HOME/.venvs/osworld-web/bin/activate"
python3 -m pip install 'huggingface_hub>=0.34'
hf auth login
```

If you already have the approved archives, you can skip login and pass
`--inputs /absolute/path/to/archives` to each full build. See the
[archive list](https://github.com/Task-Web/OSWorld-web/blob/1dcc6b45649ed0f3e831a9550c6afb910a1e94fc/v2_2/README.md#builds-that-need-gated-data).
Use a clean checkout so the recorded Git commit identifies your sources.

Choose an unused release date in `YYYYMMDD` format. The snapshot already
contains a manifest for `20261219`. The publisher refuses to overwrite an
existing release file. Replace the example date below and keep the same
shell for subsequent commands.

```bash
VERSION=20270115
python3 scripts/build_web.py --all --tag "$VERSION"
```

This prepares the full set locally, including pinned upstream images and
Rental services. If you only need local images, stop here. If you intend
to publish immediately, you can skip this last command because the
publisher also builds the full set.

## 4. Publish to your GHCR namespace

Install Skopeo and use Docker versions that support `docker image inspect
--platform` and `docker push --platform`. Choose a lowercase GitHub user or
organization name where your account can create, read and write packages.
Replace `example-org` below. Review the destination and count before
signing in. The pinned snapshot should produce 70 lines beginning with
`Push`.

```bash
OWNER=example-org
set -o pipefail
python3 scripts/build_web.py --all --tag "$VERSION" --push-ghcr "$OWNER" \
  --dry-run | grep '^Push '
```

Use one publisher per release date. Authenticate interactively with both
clients using a [GHCR credential](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry)
with package read and write access. Keep credentials on the build host.

```bash
docker login ghcr.io
skopeo login ghcr.io
python3 scripts/build_web.py --all --tag "$VERSION" --push-ghcr "$OWNER"
python3 scripts/web_images.py verify --all --version "$VERSION"
```

After a successful upload the builder writes
`docs/releases/YYYYMMDD.json` with the destination registry, source
commit, manifest digest and configuration ID for each component. Use
this generated file for your release. Rebuilding can change digests even
when the component names match an earlier release.

If a transfer fails before the manifest is written, retry with the same
inputs, date and Docker cache. The publisher reuses identical tags and
stops on conflicting content. Investigate any mismatch before choosing a
new date.

### Make downloads public if desired

Uploading does not change package visibility. Check the destination's
visibility and redistribution rights before uploading. Some images contain
files from gated datasets. Anyone who can pull an image can extract its
layers. Approval to download inputs alone does not establish permission
to redistribute them.

For anonymous downloads, a package administrator must set each intended
package to **Public** in GitHub's **Package settings**. Review all retained
versions first. Visibility applies to the whole package and
[GitHub does not allow switching a public package back to private](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility).
Test from a clean machine with no GHCR login before announcing the release.

## 5. Verify and use a published release

Distribute the generated JSON manifest with the release. On a machine with
the website scripts, set `MANIFEST` to the file you received. For a private
release, sign in to GHCR with read access using Skopeo and Docker first.

```bash
MANIFEST=/absolute/path/to/release.json
python3 scripts/web_images.py list --all --manifest "$MANIFEST"
python3 scripts/web_images.py verify --all --manifest "$MANIFEST"
python3 scripts/web_images.py pull --image nginx-base --manifest "$MANIFEST"
```

The first command lists the exact image references. The second checks
remote manifests and configuration IDs. The last downloads one image
and checks it locally. Use `pull --all` instead of `pull --image nginx-base`
to download the complete set.

For a runner that uses `runner/web_release.json`, copy the **registry**
and **version** fields from the verified manifest into that configuration.
For the example above the settings are

```json
{
  "registry": "ghcr.io/example-org/osworld-web",
  "version": "20270115"
}
```

Apply the same settings on the controller running the Host Artifact Relay
and restart the relay. For public GHCR images use `--oci_auth_mode none`
and omit GHCR credentials. For private images configure the relay with
read access. Test with a fresh companion and an empty relay cache so a
previously cached tag cannot hide a failed download. Publishing the images
does not change any runner configuration automatically.
