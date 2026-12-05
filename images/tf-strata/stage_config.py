"""Write the serving config: config.template.json with @STAGE@ and @MODEL@ replaced by the mounted paths.
STRATA_CONV_CACHE_MIB, if set, replaces --conversation-cache-mib (host RAM; armC's 24576 by default).
STRATA_MODEL_NAME, if set, replaces model_name (the alias /v1/models lists and requests use).
Usage: stage_config.py <template> <out> <stage-dir> <model-gguf>"""
import json, os, sys
tpl, out, stage, model = sys.argv[1:5]
text = open(tpl).read().replace("@STAGE@", stage).replace("@MODEL@", model)
cfg = json.loads(text)
mib = os.environ.get("STRATA_CONV_CACHE_MIB", "").strip()
if mib:
    assert mib.isdigit(), f"STRATA_CONV_CACHE_MIB must be a whole number of MiB, not {mib!r}"
    cfg["args"][cfg["args"].index("--conversation-cache-mib") + 1] = mib
cfg["log"] = os.path.join(os.path.dirname(os.path.abspath(out)), "engine.log")   # tf-serve echoes it to stdout
name = os.environ.get("STRATA_MODEL_NAME", "").strip()
if name:
    cfg["model_name"] = name
assert "@" not in json.dumps(cfg["args"]) + cfg["tokenizer"], "unreplaced placeholder"
with open(out, "w") as f:
    json.dump(cfg, f, indent=1)
print(f"stage_config: {out} (model {model}, stage {stage}, alias {cfg['model_name']}, "
      f"conversation cache {cfg['args'][cfg['args'].index('--conversation-cache-mib') + 1]} MiB)")
