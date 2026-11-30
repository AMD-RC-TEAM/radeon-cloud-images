"""Start the Qwen Image 2.1 download (fetch_models.sh) in the background when JupyterLab starts.

Radeon Cloud starts every instance with its own command (`jupyter lab`), so an image cannot use CMD or an entrypoint;
jupyter_server loads this extension at start-up (enabled in {sys.prefix}/etc/jupyter/jupyter_server_config.d/).
Skipped when the models are already there. Never raises: a problem here must not stop JupyterLab.
"""
import os, subprocess


def _jupyter_server_extension_points():
    return [{"module": "dcl_models_autostart"}]


def _load_jupyter_server_extension(app):
    try:
        d = os.environ.get("DREAM_CIRCUIT_MODELS_DIR", "/workspace/dream-circuit-lap/models/qwen-image-2.1")
        status = os.path.join(d, ".status")
        if os.path.isfile(status) and open(status).read().strip() == "ready":
            return              # already downloaded and verified
        subprocess.Popen(["sh", "/opt/dream-circuit-lap/fetch_models.sh"], stdout=open("/tmp/dream-circuit-models.log", "ab"),
                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        app.log.info("dcl_models_autostart: downloading the Qwen Image 2.1 files; status in %s/.status", d)
    except Exception as e:      # noqa: BLE001
        app.log.warning(f"dcl_models_autostart: not started: {e!r}")
