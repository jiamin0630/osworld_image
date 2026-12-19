import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build
import cold
import shutil


class PublicWeb(unittest.TestCase):
    def test_cold_requires_canonical_private_unencrypted_root(self):
        volume = dict(
            Encrypted=False, VolumeSize=80, VolumeType="gp3", SnapshotId="snap"
        )
        image = dict(
            Public=False,
            State="available",
            SourceImageId=cold.SOURCE,
            RootDeviceName="/dev/sda1",
            BlockDeviceMappings=[dict(DeviceName="/dev/sda1", Ebs=volume)],
        )
        self.assertEqual(cold.validate_image(image), "snap")
        image["BlockDeviceMappings"].insert(
            0, dict(DeviceName="/dev/sdb", VirtualName="ephemeral0")
        )
        self.assertEqual(cold.validate_image(image), "snap")
        with self.assertRaises(ValueError):
            cold.validate_image(image | dict(RootDeviceName="/dev/sdb"))
        with self.assertRaises(ValueError):
            cold.validate_image(
                image | dict(BlockDeviceMappings=image["BlockDeviceMappings"] * 2)
            )
        for change in (
            dict(Public=True),
            dict(State="pending"),
            dict(SourceImageId="old"),
        ):
            with self.assertRaises(ValueError):
                cold.validate_image(image | change)
        for change in (
            dict(Encrypted=True),
            dict(VolumeSize=100),
            dict(VolumeType="gp2"),
        ):
            with self.assertRaises(ValueError):
                cold.validate_image(
                    image
                    | dict(
                        BlockDeviceMappings=[
                            dict(DeviceName="/dev/sda1", Ebs=volume | change)
                        ]
                    )
                )

    def test_private_encrypted_candidate_requires_explicit_mode(self):
        image = dict(
            Public=False,
            State="available",
            SourceImageId=cold.SOURCE,
            RootDeviceName="/dev/sda1",
            BlockDeviceMappings=[
                dict(
                    DeviceName="/dev/sda1",
                    Ebs=dict(
                        Encrypted=True,
                        VolumeSize=80,
                        VolumeType="gp3",
                        SnapshotId="snap",
                    ),
                )
            ],
        )
        self.assertEqual(cold.validate_image(image, encrypted=True), "snap")
        with self.assertRaises(ValueError):
            cold.validate_image(image)
        with self.assertRaises(ValueError):
            cold.validate_image(image | dict(Public=True), encrypted=True)

    def test_distributable_sources(self):
        files = dict((name, path) for path, name in build.inputs())
        sources = json.loads(files["docker/sources.lock.json"].read_text())
        self.assertEqual(len(sources), 8)
        self.assertEqual(sum("upstream" in spec for spec in sources.values()), 4)
        for name, spec in sources.items():
            self.assertIn(f"osworld-web/{name}:20261219", spec["tags"])
            if "upstream" in spec:
                self.assertRegex(
                    spec["upstream"], r"^docker.io/.+@sha256:[0-9a-f]{64}$"
                )
                self.assertTrue(spec["diff_ids"])
            else:
                self.assertIn(f"docker/{name}/Dockerfile", files)
        for source in list(files.values()) + [
            build.ROOT / "ansible/playbook.yml",
            build.ROOT / "build.py",
        ]:
            self.assertNotRegex(
                source.read_text(),
                r"ghcr[.]io|dkr[.]ecr[.]|WEB_OPERATOR_|WEB_REGISTRY_",
            )

    def test_aws_seal(self):
        seal = (build.ROOT / "ansible/seal.sh").read_text()
        for home in ("/home/user", "/home/oswbuild", "/home/ubuntu", "/root"):
            self.assertIn(home, seal)
        self.assertIn("authorized_keys", seal)
        base = (build.ROOT / "runtime/provision_web_companion_base.sh").read_text()
        self.assertIn("PasswordAuthentication no", base)
        self.assertIn("passwd -l", base)
        self.assertNotIn("chpasswd", base)

    @patch.dict(
        os.environ,
        {
            "BUILDER_CIDR": "192.0.2.1/32",
            "AWS_SUBNET_ID": "subnet",
        },
    )
    def test_settings(self):
        self.assertEqual(build.settings(), ("subnet", "192.0.2.1/32"))
        for name, value in (
            ("BUILDER_CIDR", "0.0.0.0/0"),
            ("BUILDER_CIDR", "::1/128"),
        ):
            with patch.dict(os.environ, {name: value}), self.assertRaises(ValueError):
                build.settings()

    def test_runtime_pins_and_bundles(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "standalone"
            shutil.copytree(build.ROOT / "runtime", target / "runtime")
            for lock in build.ROOT.glob("*.sha256"):
                shutil.copy(lock, target)
            shutil.copytree(build.ROOT / "ansible", target / "ansible")
            with patch.object(build, "ROOT", target):
                bundle = Path(temp) / "web.tar.gz"
                build.pack(bundle)
                with tarfile.open(bundle) as tar:
                    self.assertIn("docker/images.py", tar.getnames())
                    self.assertEqual(len(tar.getnames()), len(set(tar.getnames())))
                    for name in (
                        "runtime.sha256",
                        "evaluator.sha256",
                        "evaluator/provision_dreamsim_runtime.sh",
                        "cold.sh",
                    ):
                        self.assertIn(name, tar.getnames())
                (build.ROOT / "runtime/provision_web_companion_base.sh").write_text(
                    "drift"
                )
                with self.assertRaises(ValueError):
                    build.pack(bundle)

    def test_build_volume_encrypted_before_snapshot(self):
        template = (build.ROOT / "packer/aws.pkr.hcl").read_text()
        self.assertIn(cold.SOURCE, template)
        self.assertNotIn("encrypt_boot", template)
        self.assertRegex(template, r"encrypted\s*=\s*var\.encrypt_volume")
        self.assertRegex(template, r'variable "encrypt_volume"[^}]*default\s*=\s*false')
        self.assertRegex(template, r"volume_size\s*=\s*80")
        self.assertIn("temporary_security_group_source_cidrs", template)

    @patch.object(cold, "check_guest", side_effect=RuntimeError("offline check failed"))
    @patch.object(cold.boto3, "client")
    def test_failed_guest_verification_retires_clone_and_invalidates_report(
        self, client, _guest
    ):
        ec2 = client.return_value
        ec2.describe_images.return_value = {
            "Images": [
                dict(
                    Public=False,
                    State="available",
                    SourceImageId=cold.SOURCE,
                    RootDeviceName="/dev/sda1",
                    BlockDeviceMappings=[
                        dict(
                            DeviceName="/dev/sda1",
                            Ebs=dict(
                                Encrypted=True,
                                VolumeSize=80,
                                VolumeType="gp3",
                                SnapshotId="snap",
                            ),
                        )
                    ],
                )
            ]
        }
        ec2.describe_snapshots.return_value = {
            "Snapshots": [dict(Encrypted=True, VolumeSize=80, State="completed")]
        }
        ec2.describe_subnets.return_value = {"Subnets": [dict(VpcId="vpc")]}
        ec2.create_security_group.return_value = {"GroupId": "sg-cold"}
        ec2.describe_security_groups.side_effect = [
            {"SecurityGroups": [dict(IpPermissionsEgress=[dict(IpProtocol="-1")])]},
            {"SecurityGroups": [dict(IpPermissionsEgress=[])]},
        ]
        ec2.run_instances.return_value = {"Instances": [dict(InstanceId="i-cold")]}
        ec2.describe_instances.return_value = {
            "Reservations": [dict(Instances=[dict(PublicIpAddress="192.0.2.2")])]
        }
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest-web.json"
            manifest.write_text(
                '{"builds":[{"artifact_id":"us-east-1:ami-target","custom_data":{"encrypt_volume":"true","source_ami":"'
                + cold.SOURCE
                + '"}}]}'
            )
            report = Path(temp) / "cold-web.json"
            report.write_text("stale")
            with self.assertRaisesRegex(RuntimeError, "offline check failed"):
                cold.verify(manifest, "subnet", "192.0.2.1/32")
            self.assertFalse(report.exists())
        ec2.revoke_security_group_egress.assert_called_once()
        self.assertEqual(
            ec2.run_instances.call_args.kwargs["MetadataOptions"],
            {"HttpEndpoint": "disabled"},
        )
        ec2.terminate_instances.assert_called_once_with(InstanceIds=["i-cold"])
        ec2.delete_security_group.assert_called_once_with(GroupId="sg-cold")


class ColdCloneTests(unittest.TestCase):
    def test_http_probe_uses_controller_network(self):
        with patch.object(cold, "build_opener") as client:
            response = client.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"returncode": 0, "output":"ready"}'
            self.assertEqual(cold.execute("192.0.2.1", "true"), "ready")
            req = client.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, "http://192.0.2.1:5000/execute")
            self.assertEqual(json.loads(req.data)["shell"], False)
            response.read.return_value = b'{"returncode": 1, "error":"failed"}'
            with self.assertRaises(RuntimeError):
                cold.execute("192.0.2.1", "false")

    @patch.object(cold, "audit_guest")
    def test_long_job_failure_does_not_pass(self, audit):
        with patch.object(cold, "ready", return_value="identity"), patch.object(
            cold.time, "sleep"
        ), patch.object(
            cold, "execute", side_effect=["", "running", "1", "job failed"]
        ):
            with self.assertRaisesRegex(RuntimeError, "Offline guest"):
                cold.check_guest("192.0.2.1")

    def test_missing_encryption_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            cold.boto3, "client"
        ) as client:
            p = Path(tmp) / "manifest-web.json"
            p.write_text(
                json.dumps(
                    {
                        "builds": [
                            dict(
                                custom_data={"source_ami": cold.SOURCE},
                                artifact_id="us-east-1:ami-test",
                            )
                        ]
                    }
                )
            )
            client.return_value.describe_images.return_value = {"Images": [{}]}
            with self.assertRaisesRegex(ValueError, "encryption"):
                cold.verify(p, "subnet", "192.0.2.1/32")
            client.return_value.run_instances.assert_not_called()


class GenericTests(unittest.TestCase):
    def test_generic_playbook_and_owner_reconnection(self):
        import generic_build
        from unittest.mock import MagicMock
        from contextlib import chdir

        ssh = MagicMock()
        with chdir(build.ROOT), patch.object(
            sys,
            "argv",
            [
                "generic_build.py",
                "--host",
                "builder.example.org",
                "--key",
                "/tmp/mock-key",
            ],
        ), patch.object(generic_build.subprocess, "run", ssh):
            generic_build.main()
        play = ssh.call_args_list[-2]
        self.assertIn("oswbuild", play.args[0])
        self.assertEqual(play.kwargs["env"]["ANSIBLE_PIPELINING"], "True")
        self.assertEqual(play.kwargs["env"]["WEB_GENERIC"], "1")
        last = ssh.call_args_list[-1]
        self.assertIn("user@builder.example.org", last.args[0])
        self.assertTrue(last.kwargs["check"])
