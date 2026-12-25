"""Offline checks for the portable skill launcher. No model or network needed."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/scan-normalizer/scripts"))
import bootstrap


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "test 空白"

    def test_existing_venv_is_read_only(self):
        legacy = self.root / "venv" / bootstrap.PYTHON
        with patch.object(bootstrap, "ready", side_effect=lambda path: path == legacy), \
             patch.object(bootstrap.subprocess, "run") as command:
            self.assertEqual(bootstrap.provision(self.root), legacy)
            self.assertFalse(self.root.exists())
            command.assert_not_called()

    def test_environment_reused_and_new_requirements_installed_separately(self):
        req = self.root.parent / "packages.txt"
        req.write_bytes(b"package==1\n")
        with patch.object(bootstrap, "REQUIREMENTS", req), \
             patch.object(bootstrap, "ready", side_effect=lambda path: "py311-" in str(path)), \
             patch.object(bootstrap.subprocess, "run") as command:
            exe = bootstrap.provision(self.root)
            self.assertEqual(command.call_count, 3)
            pip = command.call_args_list[1].args[0]
            self.assertEqual(pip[0], exe)
            self.assertIn("--require-virtualenv", pip)
            self.assertEqual(pip[-1], req)
            req.write_bytes(b"package==1\r\n")
            self.assertEqual(bootstrap.provision(self.root), exe)
            self.assertEqual(command.call_count, 3)
            req.write_bytes(b"package==2\n")
            self.assertNotEqual(bootstrap.provision(self.root), exe)
            self.assertEqual(command.call_count, 6)

    def test_failed_setup_can_retry(self):
        with patch.object(bootstrap, "ready", return_value=False), \
             patch.object(bootstrap.subprocess, "run", side_effect=[None,
                          subprocess.CalledProcessError(2, "pip"), None, None, None]):
            with self.assertRaises(subprocess.CalledProcessError):
                bootstrap.provision(self.root)
            self.assertFalse(list(self.root.glob("*/.ready")))
            bootstrap.provision(self.root)
            self.assertEqual(len(list(self.root.glob("*/.ready"))), 1)

    def test_unmanaged_directory_not_modified(self):
        key = hashlib.sha256(bootstrap.REQUIREMENTS.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
        ext = self.root / ("py311-" + key)
        ext.mkdir(parents=True)
        with self.assertRaises(ValueError):
            bootstrap.provision(self.root)
        self.assertEqual(list(ext.iterdir()), [])

    def test_dispatch_preserves_arguments_and_exit_code(self):
        args = ["--src", "社会 １.pdf", "--out", "output"]
        with patch.dict(os.environ, {"SCAN_NORMALIZER_HOME": str(self.root)}), \
             patch.object(bootstrap.sys, "version_info", (3,11,0)), \
             patch.object(bootstrap, "provision", return_value="python") as prepare, \
             patch.object(bootstrap.subprocess, "call", return_value=8) as command:
            self.assertEqual(bootstrap.main(args), 8)
            prepare.assert_called_once_with(self.root)
            self.assertEqual(command.call_args.args[0][-5:], [bootstrap.SCRIPTS / "run.py", *args])
            bootstrap.main(["--compare", "before.pdf", "after.pdf", "truth.json"])
            self.assertEqual(command.call_args.args[0][-4], bootstrap.SCRIPTS / "compare.py")
            bootstrap.main(["--setup-only"])
            self.assertEqual(command.call_args.args[0][-1], bootstrap.PREFETCH)
