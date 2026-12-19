"""Cold-boot one owned Web candidate with no outbound routes through its SG."""

import json
import hashlib
from datetime import datetime, timezone
from urllib.request import ProxyHandler, Request, build_opener
from pathlib import Path
import time
import uuid

import boto3
from botocore.exceptions import ClientError

SOURCE = "ami-055190852d0d98467"


def validate_image(image, encrypted=False):
    (root,) = [d for d in image["BlockDeviceMappings"] if "Ebs" in d]
    if root["DeviceName"] != image["RootDeviceName"]:
        raise ValueError("Unexpected EBS root device")
    volume = root["Ebs"]
    if (
        image["Public"]
        or image["State"] != "available"
        or volume["Encrypted"] != encrypted
        or volume["VolumeSize"] != 80
        or volume["VolumeType"] != "gp3"
        or image["SourceImageId"] != SOURCE
    ):
        raise ValueError("Wrong source, visibility, state or root volume")
    return volume["SnapshotId"]


def execute(ip, *args):
    """Use the same isolated osworld-server endpoint as the runner."""
    req = Request(
        f"http://{ip}:5000/execute",
        data=json.dumps(
            {"command": list(args), "shell": False, "timeout": 30}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(req, timeout=40) as response:
        result = json.load(response)
    if result.get("returncode") != 0:
        raise RuntimeError(f"Guest command failed: {result.get('error')}")
    return result["output"].strip()


def ready(ip):
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            identity = execute(
                ip,
                "sudo",
                "-n",
                "sha256sum",
                "/etc/ssh/ssh_host_ed25519_key.pub",
                "/etc/machine-id",
            )
            if len(identity.splitlines()) == 2:
                return identity
        except (OSError, RuntimeError) as error:
            print("Waiting for HTTP guest", error, flush=True)
        time.sleep(5)
    raise TimeoutError("HTTP guest did not become ready")


def audit_guest(ip):
    # No user login keys should survive an AWS capture, including cloud-init keys.
    execute(
        ip,
        "sudo",
        "-n",
        "bash",
        "-ec",
        'for f in /root/.ssh/authorized_keys* /home/*/.ssh/authorized_keys*; do test ! -s "$f"; done; '
        'test ! -e /etc/sudoers.d/oswbuild; test "$(passwd -S user | cut -d " " -f2)" = L; '
        'test "$(getent passwd oswbuild | cut -d: -f7)" = /usr/sbin/nologin',
    )
    path = Path(__file__).with_name("docker.sha256")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if (
        execute(
            ip, "sudo", "-n", "sha256sum", "/opt/osworld/cold/docker.sha256"
        ).split()[0]
        != digest
    ):
        raise ValueError("Unexpected Docker input lock")


def check_guest(ip):
    identity = ready(ip)
    audit_guest(ip)
    # A short request starts the long job exactly once. Poll without keeping
    # an HTTP connection open across offline model loading.
    execute(
        ip,
        "sudo",
        "-n",
        "systemd-run",
        "--unit=web-cold",
        "--collect",
        "/bin/bash",
        "-c",
        "(cd /opt/osworld/cold && bash cold.sh) >/run/web-cold.log 2>&1; "
        "echo $? >/run/web-cold.rc",
    )
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        time.sleep(8)
        try:
            state = execute(
                ip,
                "sudo",
                "-n",
                "sh",
                "-c",
                "if test -s /run/web-cold.rc; then cat /run/web-cold.rc; else echo running; fi",
            )
        except OSError:
            continue
        if state == "running":
            continue
        output = execute(ip, "sudo", "-n", "cat", "/run/web-cold.log")
        print(output, flush=True)
        if state != "0":
            raise RuntimeError("Offline guest checks failed")
        return identity, output
    raise TimeoutError("Offline checks exceeded 20 minutes")


def verify(manifest, subnet, cidr):
    report = manifest.with_name("cold-web.json")
    profile = manifest.with_name("profile-web.json")
    profile.unlink(missing_ok=True)
    report.unlink(missing_ok=True)
    record = json.loads(manifest.read_text())["builds"][-1]
    if record["custom_data"]["source_ami"] != SOURCE:
        raise ValueError("Unexpected source AMI")
    ami = record["artifact_id"].split(":")[-1]
    ec2 = boto3.client("ec2", region_name="us-east-1")
    (image,) = ec2.describe_images(Owners=["self"], ImageIds=[ami])["Images"]
    setting = record["custom_data"].get("encrypt_volume")
    if setting not in ("true", "false") or not record["artifact_id"].startswith(
        "us-east-1:"
    ):
        raise ValueError("Missing or invalid volume encryption setting or region")
    encrypted = setting == "true"
    snapshot = validate_image(image, encrypted)
    (root,) = ec2.describe_snapshots(OwnerIds=["self"], SnapshotIds=[snapshot])[
        "Snapshots"
    ]
    if (
        root["Encrypted"] != encrypted
        or root["VolumeSize"] != 80
        or root["State"] != "completed"
    ):
        raise ValueError("Unexpected root snapshot")
    vpc = ec2.describe_subnets(SubnetIds=[subnet])["Subnets"][0]["VpcId"]
    name = "web-v22-offline-" + uuid.uuid4().hex[:12]
    sg = ec2.create_security_group(
        GroupName=name, Description="Web cold check", VpcId=vpc
    )["GroupId"]
    ids = []
    try:
        (group,) = ec2.describe_security_groups(GroupIds=[sg])["SecurityGroups"]
        if group["IpPermissionsEgress"]:
            ec2.revoke_security_group_egress(
                GroupId=sg, IpPermissions=group["IpPermissionsEgress"]
            )
        if ec2.describe_security_groups(GroupIds=[sg])["SecurityGroups"][0][
            "IpPermissionsEgress"
        ]:
            raise ValueError("Egress still enabled")
        ec2.authorize_security_group_ingress(
            GroupId=sg, IpProtocol="tcp", FromPort=5000, ToPort=5000, CidrIp=cidr
        )
        launch = dict(
            ImageId=ami,
            MinCount=1,
            MaxCount=1,
            ClientToken=name,
            InstanceType="m6i.large",
            MetadataOptions={"HttpEndpoint": "disabled"},
            NetworkInterfaces=[
                dict(
                    DeviceIndex=0,
                    SubnetId=subnet,
                    Groups=[sg],
                    AssociatePublicIpAddress=True,
                )
            ],
            TagSpecifications=[
                dict(ResourceType="instance", Tags=[dict(Key="Name", Value=name)])
            ],
        )

        def boot(suffix):
            launch["ClientToken"] = name + suffix
            (instance,) = ec2.run_instances(**launch)["Instances"]
            instance_id = instance["InstanceId"]
            ids.append(instance_id)
            print("Checking", ami, snapshot, instance_id, flush=True)
            ec2.get_waiter("instance_running").wait(InstanceIds=[instance_id])
            host = ec2.describe_instances(InstanceIds=[instance_id])["Reservations"][0][
                "Instances"
            ][0]
            return host["PublicIpAddress"]

        identity, output = check_guest(boot("-first"))
        second_ip = boot("-second")
        second = ready(second_ip)
        audit_guest(second_ip)
        if set(identity.splitlines()) & set(second.splitlines()):
            raise ValueError("Clones share a host key or machine ID")
    finally:
        if ids:
            ec2.terminate_instances(InstanceIds=ids)
            ec2.get_waiter("instance_terminated").wait(InstanceIds=ids)
        for attempt in range(20):
            try:
                ec2.delete_security_group(GroupId=sg)
                break
            except ClientError as exc:
                if (
                    exc.response["Error"]["Code"] != "DependencyViolation"
                    or attempt == 19
                ):
                    raise
                time.sleep(4)
    receipt = dict(
        ami=ami,
        root_snapshot=snapshot,
        source=SOURCE,
        verified_utc=datetime.now(timezone.utc).isoformat(),
        instance_type=launch["InstanceType"],
        volume_gib=80,
        encrypted=encrypted,
        offline=True,
        clone_identities=[identity, second],
        check_output=output.splitlines(),
    )
    report.write_text(json.dumps(receipt, indent=2) + "\n")
    settings = json.loads(Path(__file__).with_name("profile.template.json").read_text())
    settings.update(
        ami_id=ami, status="validated", instance_type=launch["InstanceType"]
    )
    profile.write_text(json.dumps(settings, indent=2) + "\n")
    print("Cold checks passed", ami, snapshot, flush=True)
