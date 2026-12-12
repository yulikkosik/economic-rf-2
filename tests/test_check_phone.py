from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PhoneCheckTests(unittest.TestCase):
    def run_script(self, script, cwd):
        # Ізольований Python без сторонніх пакетів і без теки сценарію в sys.path.
        return subprocess.run(
            [sys.executable, "-I", "-S", "-X", "utf8", str(script)],
            cwd=cwd, capture_output=True, encoding="utf-8", timeout=15,
        )

    def test_catalog_from_another_directory(self):
        with TemporaryDirectory() as cwd:
            result = self.run_script(ROOT / "check_phone.py", cwd)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "Показників — 38, напрямів — 14.")
            self.assertEqual(list(Path(cwd).iterdir()), [])

    def test_invalid_catalog_reports_failure(self):
        with TemporaryDirectory() as cwd:
            project = Path(cwd) / "Копія проєкту"
            (project / "data").mkdir(parents=True)
            shutil.copytree(ROOT / "src", project / "src", ignore=shutil.ignore_patterns("__pycache__"))
            script = project / "check_phone.py"
            shutil.copyfile(ROOT / script.name, script)
            (project / "data/catalog.csv").write_text("code\n", encoding="utf-8")
            result = self.run_script(script, cwd)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Помилка каталогу. Некоректний заголовок каталогу", result.stderr)
