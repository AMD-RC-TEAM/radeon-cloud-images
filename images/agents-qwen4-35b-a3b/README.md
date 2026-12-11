# Agents · Qwen4-35B-A3B (Strata y-stack) image of a Radeon Cloud Agents release

Not a notebook image. Agents pods (Radeon-Cloud-Agents) run its command, the supervisor; the model alone is served with
`python -m radeon_agents.supervisor.strata_serve`. The default user is root, as in `images/agents-qwen38-flash-next`.

One image per model (Radeon-Cloud-Agents issue #8). An Agents release names one image per key: this one under
`qwen4-35b-a3b` (the `image` of the model in the Agents catalog), `images/agents-qwen38-flash-next` under
`qwen38-flash-next` and `images/agents-cpu` under `cpu`. It holds Strata's y-stack engine with the model's prepared
files, and the same Agents layer as the other two: the supervisor and the four harnesses at fixed versions.

| Path | What |
|---|---|
| `/opt/strata/build/strata`, `strata-numa` | The y-stack engine `images/tf-strata` serves (fork `re6/y-ship` 07c6775e8, strata-numa d576080cc; `strata.tgz` 258d43b7…, Harbor build input `rc-artifacts/strata-tf-bundle`); `/opt/strata/VERSION` |
| `/opt/strata/control`, `/opt/strata/venv` | Strata's OpenAI server and its Python (with `jsonschema`, as `images/tf-strata`) |
| `/opt/strata/data/df2-own135k-vocab.bin` | The DFlash2 draft vocabulary from the engine bundle (`STRATA_DF2_DRAFT_VOCAB`) |
| `/opt/b0/current` → `/opt/b0/qwen4-y1` | The serving folder, in the b0 bundle's form so the supervisor starts it as it starts Qwen3.8: `run.sh`, `render.py`, `b0_serve.py` (the b0-1x-v3.6 bundle's), `b0-qwen4.json.in`, `bin/` linking to the engine; `/opt/b0/libs.before` = the libraries the engine loads |
| `/opt/strata/models/qwen4-35b-a3b/` | The files strata serves Qwen4-35B-A3B from beside the Q8_0 GGUF: `images/tf-strata`'s stage `strata-stage-16a96389c` (the pack, `mtp-rt/`, `expert-profile-40x256.bin`, with its `SHA256SUMS`) and `df2-q8_0.pack`, Harbor build input `rc-artifacts/strata-model-files-qwen4`, with `gguf.txt` naming the GGUF they were made from |
| `/opt/agents/...` | The Agents layer, as in `images/agents-cpu` |

`b0-qwen4.json.in` is `images/tf-strata/config.template.json` (radeon-engine5's armC: MTP depth 1, DFlash2 drafting) with
the y-stack switches the `qwen4-s0` deployment runs (RC-2, namespace `qwen4-serving`, 12-11: `STRATA_RE6_HC`,
`STRATA_RE6_ROUTER_FAST=2`, `STRATA_RE6_HEAD_Q4`, `STRATA_RE6_QSA_APPEND`, `STRATA_RE6_RSG`, `STRATA_RE4_ROUTER=2`, the five
`STRATA_RE4_FUSE_*`, `STRATA_RE4_BATCH_DF2_OVERLAP`, `STRATA_DF2_Q4`, `STRATA_DF2_HEAD_Q4`, `STRATA_DF2_GEMM_TC`,
`STRATA_DF2_PRIO`, `STRATA_DF2_DRAFT_VOCAB`, `STRATA_NORM_ROPE`, `STRATA_DF_PLE`), this image's paths, the served name
`Qwen4-35B-A3B` and two slots of 524288 tokens. The supervisor writes its catalog's slots and context into its own copy.

The model: RCI's model prewarm places `Qwen4-35B-A3B-Q8_0.gguf` (59402710432 bytes, one file) under the Agents mount,
`agents/Qwen4-35B-A3B/gguf/`. The supervisor serves it only when its name and size match `gguf.txt`.

Base: `rocm/dev-ubuntu-24.04:7.2.4-complete`, the same as `images/tf-strata`. The build's last step and the smoke check
that the Agents layer left every library strata loads unchanged.

Files shared with `images/agents-cpu` and `images/agents-qwen38-flash-next`: see that image's README; change all three.

What the smoke proves and does not: see the header of `smoke.sh`. Strata never loads its model in CI. Not measured yet:
two slots of 524288 tokens on one W7900D (`images/tf-strata` serves 4 x 262144), and one slot of 1048576 tokens (the
Agents long group). Before a release with this image is used, start one Local AI agent with Qwen4-35B-A3B on a W7900D node
with a long conversation, and place one model pod group on a serving node.
