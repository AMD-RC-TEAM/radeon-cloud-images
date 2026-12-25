"""Check the notebook image without logging file contents or environment values."""
import ast
import json
import os
from pathlib import Path
import re
import sys


CREDENTIAL_FILES = (
    ".ssh/authorized_keys", ".git-credentials", ".netrc", ".docker/config.json",
    ".config/gh/hosts.yml", ".cache/huggingface/token", ".cache/huggingface/stored_tokens",
    ".huggingface/token", ".aws/credentials", ".config/git/credentials",
    ".ssh/id_rsa", ".ssh/id_ecdsa", ".ssh/id_ed25519", ".ssh/id_dsa",
    ".ssh/id_ecdsa_sk", ".ssh/id_ed25519_sk",
)
HISTORIES = {
    ".bash_history", ".zsh_history", ".sh_history", ".ksh_history", ".ash_history",
    ".history", ".python_history", "python_history", "fish_history",
}
AUTH_TRAITS = {"token", "password", "hashed_password"}


def check_env(env):
    for name, value in env.items():
        # The upstream tokenizer library uses this boolean to enable worker threads.
        if name == "TOKENIZERS_PARALLELISM" and value.lower() in {"true", "false"}:
            continue
        if re.search(r"TOKEN|KEY|SECRET|PASSWORD", name, re.IGNORECASE):
            raise SystemExit(f"FAIL: credential-like environment name: {name}")
    print("Environment: no credential-like variables (boolean TOKENIZERS_PARALLELISM allowed)")


def walk_error(error):
    raise error


def check_home(home):
    for name in CREDENTIAL_FILES:
        if os.path.lexists(home / name):
            raise SystemExit(f"FAIL: credential file: {home / name}")
    for root, _, files in os.walk(home, onerror=walk_error):
        for name in files:
            path = Path(root, name)
            if name == "authorized_keys":
                raise SystemExit(f"FAIL: authorized_keys: {path}")
            ipython_history = ".ipython" in path.parts and name in {"history.sqlite", "history.sqlite-wal"}
            if (name in HISTORIES or ipython_history) and path.stat().st_size:
                raise SystemExit(f"FAIL: non-empty history: {path}")


def auth_key(key):
    return isinstance(key, str) and key.rsplit(".", 1)[-1].lower() in AUTH_TRAITS


def json_auth(value):
    if isinstance(value, list):
        return any(json_auth(item) for item in value)
    return isinstance(value, dict) and any(auth_key(k) or json_auth(v) for k, v in value.items())


def runtime_env(node):
    """A value read directly from the launch environment, without a baked default."""
    if isinstance(node, ast.Subscript):
        return ast.unparse(node.value) == "os.environ"
    return (isinstance(node, ast.Call) and ast.unparse(node.func) in {"os.getenv", "os.environ.get"}
            and len(node.args) == 1 and not node.keywords)


def python_auth(source, path, checked):
    # Parse configuration as data. Do not execute Python from the image during the audit.
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "load_subconfig":
            if (len(node.args) != 1 or node.keywords or not isinstance(node.args[0], ast.Constant)
                    or not isinstance(node.args[0].value, str)):
                raise ValueError("cannot resolve Jupyter config include")
            check_config_file(path.parent / node.args[0].value, checked)
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Attribute):
                    key = target.attr
                elif isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    key = target.slice.value
                else:
                    continue
                if auth_key(key) and not runtime_env(node.value):
                    return True
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and auth_key(key.value) and not runtime_env(value):
                    return True
        if isinstance(node, ast.keyword) and auth_key(node.arg) and not runtime_env(node.value):
            return True
    return False


def check_config_file(path, checked):
    path = path.resolve()
    if path in checked:
        return
    checked.add(path)
    try:
        source = path.read_text()
        fixed = json_auth(json.loads(source)) if path.suffix == ".json" else python_auth(source, path, checked)
    except (ValueError, SyntaxError, OSError):
        raise SystemExit(f"FAIL: cannot audit Jupyter config: {path}") from None
    if fixed:
        raise SystemExit(f"FAIL: Jupyter authentication setting in {path}")


def check_jupyter(directory):
    checked = set()
    for pattern in ("jupyter*config.py", "jupyter*config.json", "jupyter*config.d/*.py", "jupyter*config.d/*.json"):
        for path in directory.glob(pattern):
            check_config_file(path, checked)


if __name__ == "__main__":
    if sys.argv[1:] == ["--image-env"]:
        # Accept the JSON array from docker image inspect --format '{{json .Config.Env}}'.
        check_env(dict(entry.split("=", 1) for entry in json.load(sys.stdin)))
    elif len(sys.argv) == 1:
        from jupyter_core.paths import jupyter_config_path

        check_env(os.environ)
        configs = set(map(Path, jupyter_config_path()))
        homes = [Path("/root"), *(p for p in Path("/home").iterdir() if p.is_dir())]
        for home in homes:
            check_home(home)
            configs.update((home / ".jupyter", home / ".config/jupyter", home / ".local/etc/jupyter"))
        for directory in sorted(configs):
            check_jupyter(directory)
        print("Home directories: no authorized_keys, listed credential files or non-empty shell/Python histories")
        print("Jupyter configuration: static checks found no fixed token or password settings")
    else:
        raise SystemExit("usage: check_image_content.py [--image-env]")
