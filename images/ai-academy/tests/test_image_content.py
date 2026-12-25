import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_image_content import CREDENTIAL_FILES, check_env, check_home, check_jupyter


class ImageContentTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_authorized_keys_and_credential_files(self):
        for name in (*CREDENTIAL_FILES, "old-home/backup/authorized_keys"):
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                with self.assertRaises(SystemExit):
                    check_home(self.root)
                path.unlink()

    def test_empty_and_nonempty_histories(self):
        for name in (".python_history", ".bash_history", ".local/share/fish/fish_history",
                     ".ipython/profile_default/history.sqlite"):
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                check_home(self.root)
                path.write_text("fixture")
                with self.assertRaises(SystemExit):
                    check_home(self.root)
                path.unlink()

    def test_jupyter_auth_settings(self):
        config = self.root / "jupyter_server_config.py"
        for setting in ('c.ServerApp.token = "fixture"', 'c.NotebookApp.password = value',
                        'c.PasswordIdentityProvider.hashed_password = os.getenv("PASSWORD", "fixture")'):
            config.write_text(setting)
            with self.assertRaises(SystemExit):
                check_jupyter(self.root)
        config.write_text('c.IdentityProvider.token = os.environ["JUPYTER_TOKEN"]')
        check_jupyter(self.root)
        snippets = self.root / "jupyter_server_config.d"
        snippets.mkdir()
        (snippets / "auth.json").write_text('{"PasswordIdentityProvider": {"hashed_password": "fixture"}}')
        with self.assertRaises(SystemExit):
            check_jupyter(self.root)

    def test_env_names_and_tokenizer_switch(self):
        check_env({"TOKENIZERS_PARALLELISM": "false"})
        for key in ("HF_TOKEN", "API_KEY", "CLIENT_SECRET", "TOKENIZERS_PARALLELISM"):
            with self.subTest(key=key), self.assertRaises(SystemExit) as result:
                check_env({key: "fixture-must-stay-private"})
            self.assertNotIn("fixture-must-stay-private", str(result.exception))

    def test_jupyter_config_include(self):
        config = self.root / "jupyter_server_config.py"
        config.write_text('load_subconfig("common.py")')
        common = self.root / "common.py"
        common.write_text('c.ServerApp.port = 8888')
        check_jupyter(self.root)
        common.write_text('c.IdentityProvider.token = "fixture"')
        with self.assertRaises(SystemExit):
            check_jupyter(self.root)
        config.write_text('load_subconfig(get_path())')
        with self.assertRaises(SystemExit):
            check_jupyter(self.root)
