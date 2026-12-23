"""Fetch only the two UD-Q4_K_M shards and the Qwen4 compatibility tokenizer."""
import os
import subprocess
from pathlib import Path
from modelscope import snapshot_download

root = Path(os.getenv("RC_DATA", "/workspace")).resolve()
root.mkdir(parents=True, exist_ok=True)
for repo, directory, pattern in [
    ("unsloth/Qwen4-35B-A3B-GGUF", "gguf", "UD-Q4_K_M/*"),
    ("Qwen/Qwen4-35B-A3B", "token", "tokenizer-compat/*"),
]:
    snapshot_download(repo, local_dir=str(root / directory), allow_patterns=[pattern])
subprocess.run(["sha256sum", "-c", str(Path(__file__).with_name("checksums.txt").resolve())],
               cwd=root, check=True)
