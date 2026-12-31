# Reuse the A1 trunk across Qwen4 Local AI launches

This tool targets the A1 / DFlash2-Agent overlay containing `/opt/agents4/engine.tgz` and the e3fd1a1 Strata engine. The image digest in [render.py](render.py) selects its workspace patch. It has a different layout from the Q8 image proposed in #114.

## Prepare each eligible node

1. Run [prepare.sh](prepare.sh) with Bash in a fresh, single-use container of the pinned image. Use the same read-only A1 mount as the workspace at `/model-mounts/agents-a1-test` so the image's `/weights` symlink resolves. Supply a writable empty `/tmp` and mount an operator-owned, release-specific node directory at `/dst`. Reserve at least 30 GB of free space. No GPU or network access is needed.
2. Check for a successful exit and the final `ready/version` file on every node. The job checks the source weights, builds the trunk and pack with the image tools, verifies both output hashes and publishes them together by a same-filesystem rename. A second job cannot replace an existing cache. Keep this directory and the matching weights immutable for the life of the release.
3. Render the existing workspace patch with the absolute **node** path ending in `ready`. Review the diff and deploy it with the normal Agents release process. Only schedule on prepared nodes. Preserve the original patch for rollback.

```sh
python3 tools/agents-qwen4/render.py pod-patch.json /data/models/q4-a1-e3fd1a1/ready > pod-patch.next.json
```

Each launch mounts the directory read-only and checks the version, file sizes and required metadata. The workspace still runs its private engine, model health check and first inference. Code and configuration come from the pinned image. A missing or incomplete cache fails startup. Restore the old patch to return to per-launch preparation. Retain caches referenced by running workspaces.

## Verification

Run `python3 tools/agents-qwen4/test_startup.py` on Linux. The tests use a synthetic archive and sparse files. For GPU acceptance, start DSH and OpenCode, verify a model response and the web endpoint, and compare the logged engine arguments with the old entrypoint.

One pre-change DSH launch spent about 86 seconds before the supervisor started. Three isolated trials of the deployed prototype reached both model and app readiness in 21.64 s and 23.66 s (DSH) and 19.50 s (dual-GPU OpenCode). These timings start at Pod creation. Storage provisioning, public relay, browser and queue time were outside this measurement. The production prototype used a fixed staging name and manual output digest comparison. This tool uses a per-job directory and enforces the recorded hashes before publication.
