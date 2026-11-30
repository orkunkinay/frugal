from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InstallTests(unittest.TestCase):
    def test_installs_and_removes_only_own_links(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            for agent, directory in (("codex", ".agents"), ("claude-code", ".claude")):
                with self.subTest(agent=agent):
                    command = [sys.executable, str(ROOT / "scripts/install.py"), "--agent", agent,
                               "--project", str(project)]
                    link = project / directory / "skills" / "frugal"
                    subprocess.run(command, check=True, capture_output=True, timeout=5)
                    self.assertEqual(link.resolve(), ROOT)
                    subprocess.run(command, check=True, capture_output=True, timeout=5)
                    subprocess.run(command + ["--remove"], check=True, capture_output=True, timeout=5)
                    self.assertFalse(link.is_symlink())
                    link.mkdir()
                    collision = subprocess.run(command, capture_output=True, timeout=5)
                    removal = subprocess.run(command + ["--remove"], capture_output=True, timeout=5)
                    self.assertEqual(collision.returncode, 1)
                    self.assertEqual(removal.returncode, 2)
                    self.assertTrue(link.is_dir())
