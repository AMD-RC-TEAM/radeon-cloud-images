"""CPU-only tests with a tiny stand-in engine archive and temporary mounts."""
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest

from render import CACHE, IMAGE, render

HERE = Path(__file__).parent


class Startup(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ready = self.root / "ready"
        self.patch = {"image_patches": {IMAGE: {
            "pod": {"volumes": [{"name": "weights"}]},
            "container": {"command": ["/opt/agents4/workspace.sh"], "volumeMounts": [
                {"name": "weights", "mountPath": "/model-mounts/agents-a1-test", "readOnly": True}]}
        }, "cpu": {"unchanged": True}}}

    def test_patch_only_changes_the_pinned_image(self):
        result = render(self.patch, self.ready)["image_patches"]
        self.assertEqual(result["cpu"], {"unchanged": True})
        q4 = result[IMAGE]
        self.assertEqual(q4["pod"]["volumes"][-1]["hostPath"], {"path": str(self.ready), "type": "Directory"})
        self.assertEqual(q4["container"]["volumeMounts"][-1]["mountPath"], CACHE)
        self.assertTrue(q4["container"]["volumeMounts"][-1]["readOnly"])
        with self.assertRaises(ValueError):
            render(self.patch, self.ready)

    def test_reject_changed_launch_or_missing_mount(self):
        with self.assertRaises(ValueError):
            render(self.patch, Path("ready"))
        self.patch["image_patches"][IMAGE]["container"]["volumeMounts"].clear()
        with self.assertRaises(ValueError):
            render(self.patch, self.ready)

    def test_failed_prepare_does_not_publish_or_replace_a_cache(self):
        # Only use disposable fixture files. The wrong digest must prevent publication.
        script = (HERE / "prepare.sh").read_text()
        script = script.replace("/tmp/rc", str(self.root / "scratch")).replace("/dst", str(self.root))
        script = script.replace("/opt/agents4/engine.tgz", str(self.root / "engine.tgz"))
        script = script.replace("30000000000", "1")
        with tarfile.open(self.root / "engine.tgz", "w:gz") as archive:
            for name, content in [("prepare.sh", "bash split.sh"),
                                  ("split.sh", f"mkdir {self.root}/scratch/trunk-pack; echo bad >{self.root}/scratch/trunk.gguf")]:
                (self.root / name).write_text(content)
                archive.add(self.root / name, arcname=name)
        result = subprocess.run(["bash", "-ec", script], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAILED", result.stdout, result.stderr)
        self.assertFalse(self.ready.exists())
        self.assertEqual(list(self.root.glob(".stage.*")), [])
        self.ready.mkdir()
        (self.ready / "version").write_text("existing")
        result = subprocess.run(["bash", "-ec", script], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.ready / "version").read_text(), "existing")

    def launch(self):
        entry = render(json.loads(json.dumps(self.patch)), self.ready)["image_patches"][IMAGE]["container"]["command"][2]
        for path, relative in [(CACHE, "ready"), ("/tmp/rc", "run"), ("/opt/agents4/engine.tgz", "engine.tgz"),
                               ("/workspace\n", "workspace\n")]:
            entry = entry.replace(path, str(self.root / relative))
        entry = entry.replace("exec /opt/agents/venv/bin/python -m radeon_agents.supervisor.main",
                              'test -x "$AGENTS_STRATA_COMMAND"')
        return subprocess.run(["bash", "-ec", entry], capture_output=True, text=True,
                              env={"AGENTS_MODE": "gpu", "AGENTS_MODEL": "Qwen4-35B-A3B", "PATH": "/usr/bin:/bin"})

    def test_fail_closed_before_unpacking(self):
        self.ready.mkdir()
        (self.ready / "version").write_text("wrong")
        self.assertNotEqual(self.launch().returncode, 0)
        (self.ready / "version").write_text("98b164a4-e3fd1a1")
        (self.ready / "trunk.gguf").write_bytes(b"truncated")
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertFalse((self.root / "run").exists())

    def test_read_only_reuse_without_running_split_or_rehashing(self):
        (self.root / "workspace").mkdir()
        (self.ready / "trunk-pack/tokenizer").mkdir(parents=True)
        (self.ready / "version").write_text("98b164a4-e3fd1a1")
        for path in ["trunk-pack/index.txt", "trunk-pack/tokenizer/vocab.json"]:
            (self.ready / path).write_text("ok")
        for path, size in [("trunk.gguf", 24125226112), ("trunk-pack/dense.bin", 809652736)]:
            with (self.ready / path).open("wb") as f:
                f.truncate(size)
        files = {"prepare.sh": "set -eu\nsha256sum -c - <<EOF\ninvalid\nEOF\ntouch linked\nbash split.sh\n",
                 "split.sh": "exit 15", "control.sh": "test -f linked",
                 "candidate.sh": "mkdir candidate; touch candidate/run.sh\nexec /tmp/rc/candidate/run.sh\n"}
        with tarfile.open(self.root / "engine.tgz", "w:gz") as archive:
            for path, content in files.items():
                (self.root / path).write_text(content)
                archive.add(self.root / path, arcname=path)
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in ("trunk.gguf", "trunk-pack"):
            self.assertEqual((self.root / "run" / path).resolve(), self.ready / path)


if __name__ == "__main__":
    unittest.main()
