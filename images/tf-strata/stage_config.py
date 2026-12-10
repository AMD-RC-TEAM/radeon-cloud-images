"""Write the serving config: config.template.json with @STAGE@ and @MODEL@ replaced by the mounted paths.
STRATA_CONV_CACHE_MIB, if set, replaces --conversation-cache-mib (host RAM; armC's 24576 by default).
STRATA_DF2_PACK: the DFlash2 draft pack (mounted read-only; tf-serve checks its sha256 against STRATA_DF2_SHA256).
STRATA_MODEL_NAME, if set, replaces model_name (the alias /v1/models lists and requests use).
STRATA_CPUSLICE=1 starts the engine through build/strata-numa (radeon-engine4's wrapper: this card's NUMA node and a
disjoint slice of its physical cores, so several 1-GPU pods on one node do not pin their workers to the same CPUs).
Usage: stage_config.py <template> <out> <stage-dir> <model-gguf>"""
import json, os, sys
tpl, out, stage, model = sys.argv[1:5]
df2 = os.environ.get("STRATA_DF2_PACK", "/models/qwen4-35b-a3b/df2-q8_0.pack")
text = open(tpl).read().replace("@STAGE@", stage).replace("@MODEL@", model).replace("@DF2@", df2)
cfg = json.loads(text)
mib = os.environ.get("STRATA_CONV_CACHE_MIB", "").strip()
if mib:
    assert mib.isdigit(), f"STRATA_CONV_CACHE_MIB must be a whole number of MiB, not {mib!r}"
    cfg["args"][cfg["args"].index("--conversation-cache-mib") + 1] = mib
cfg["log"] = os.path.join(os.path.dirname(os.path.abspath(out)), "engine.log")   # tf-serve echoes it to stdout
if os.environ.get("STRATA_CPUSLICE", "0").strip() == "1":
    cfg["exe"] = os.path.join(os.path.dirname(cfg["exe"]), "strata-numa")
    cfg["replica_cpus"] = False
name = os.environ.get("STRATA_MODEL_NAME", "").strip()
if name:
    cfg["model_name"] = name
assert "@" not in json.dumps(cfg["args"]) + cfg["tokenizer"] + json.dumps(cfg.get("dflash2", {})), "unreplaced placeholder"
with open(out, "w") as f:
    json.dump(cfg, f, indent=1)
print(f"stage_config: {out} (model {model}, stage {stage}, alias {cfg['model_name']}, exe {cfg['exe']}, "
      f"conversation cache {cfg['args'][cfg['args'].index('--conversation-cache-mib') + 1]} MiB)")
