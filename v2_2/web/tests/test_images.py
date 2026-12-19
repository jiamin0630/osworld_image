import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "images", ROOT / "runtime/docker/images.py"
)
images = importlib.util.module_from_spec(spec)
spec.loader.exec_module(images)


class DockerTests(unittest.TestCase):
    def test_multi_platform_index(self):
        manifest = {"config": {"digest": "config-id"}}
        index = {
            "manifests": [
                {"platform": {"os": "linux", "architecture": arch}, "digest": arch}
                for arch in ("arm64", "amd64")
            ]
        }
        with patch.object(
            images.subprocess,
            "check_output",
            side_effect=[json.dumps(index), json.dumps(manifest)],
        ) as fetch:
            self.assertEqual(images.config_id({"Id": "index"}), "config-id")
            self.assertEqual(fetch.call_args.args[0][-1], "amd64")

    def test_missing_platform_fails_closed(self):
        with patch.object(
            images.subprocess, "check_output", return_value='{"manifests":[]}'
        ):
            with self.assertRaises(ValueError):
                images.config_id({"Id": "index"})

    def test_mismatched_layers_or_alias_rejected(self):
        spec = json.loads(images.SOURCES.read_text())["postgres"]
        image = dict(Id="a", Os="linux", Architecture="amd64", RootFS={"Layers": []})
        with patch.object(images, "inspect", return_value=image):
            with self.assertRaisesRegex(ValueError, "layers"):
                images.check("postgres", spec)
        image["RootFS"]["Layers"] = spec["diff_ids"]
        with patch.object(images, "inspect", side_effect=[image, dict(image, Id="b")]):
            with self.assertRaisesRegex(ValueError, "alias"):
                images.check("postgres", spec)

    def test_offline_probe_does_not_pull(self):
        spec = json.loads(images.SOURCES.read_text())["python-base"]
        image = dict(
            Id="i", Os="linux", Architecture="amd64", RootFS={"Layers": ["layer"]}
        )
        with patch.object(images, "inspect", return_value=image), patch.object(
            images, "config_id", return_value="cfg"
        ), patch.object(images, "run") as run:
            result = images.check("python-base", spec)
            self.assertEqual(result["config_id"], "cfg")
            self.assertIn("--pull=never", run.call_args.args)
            self.assertIn("--network=none", run.call_args.args)
