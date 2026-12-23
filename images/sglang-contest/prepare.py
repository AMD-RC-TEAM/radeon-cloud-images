import json
import os
from pathlib import Path
from safetensors.torch import save_file

target = Path(os.environ["RC_MODEL"])
source = Path(os.environ["RC_TOKEN"])
for name in ("tokenizer.json", "tokenizer_config.json", "chat_template.jinja", "merges.txt", "vocab.json"):
    file = source / name
    if not file.is_file():
        raise FileNotFoundError(file)
    (target / name).symlink_to(file.resolve())
# HF metadata describes the scheduler's small, unused KV allocation only.
# All actual model dimensions, KV and recurrent states come from GGUF.
cfg = dict(architectures=["RadeonQwen4GGUF"], model_type="qwen2",
           hidden_size=128, num_attention_heads=1, num_key_value_heads=1,
           intermediate_size=256, num_hidden_layers=1, max_position_embeddings=131072,
           vocab_size=248320, bos_token_id=248044, eos_token_id=[248046,248044],
           pad_token_id=248044, torch_dtype="float16")
(target / "config.json").write_text(json.dumps(cfg))
save_file({}, target / "model.safetensors")
