"""Write the serving config: config.template.json with @STAGE@ and @MODEL@ replaced by the mounted paths.
Usage: stage_config.py <template> <out> <stage-dir> <model-gguf>"""
import json, sys
tpl, out, stage, model = sys.argv[1:5]
text = open(tpl).read().replace("@STAGE@", stage).replace("@MODEL@", model)
cfg = json.loads(text)
assert "@" not in json.dumps(cfg["args"]) + cfg["tokenizer"], "unreplaced placeholder"
with open(out, "w") as f:
    json.dump(cfg, f, indent=1)
print(f"stage_config: {out} (model {model}, stage {stage}, alias {cfg['model_name']})")
