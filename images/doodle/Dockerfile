# doodle for Creative Factory (creative.oneclickamd.ai/apps/doodle/): draw, pick a style and a model, and one W7900D (gfx1100)
# paints it: SDXL-Lightning 4-step with a scribble ControlNet, or FLUX.2 [klein] 4B. The code is apps/doodle of
# AMD-AIM/creative-factory-apps at DOODLE_COMMIT. No models in the image: /app/start.sh downloads them (about 26 GB, pinned by
# commit, through HF_ENDPOINT) into /models on first start, then serves 7860.
# A deployment needs HF_ENDPOINT set, a persistent volume of about 30 GB at /models (otherwise the weights land on the
# container's writable layer and are fetched again on every start), and a startup probe that allows about 15 minutes for
# the first start (391 s on the CI's W7900D). A failed download exits start.sh; .complete is written only after all succeed.
# Creative Factory's iframe needs allow-downloads for artwork and comparison card downloads.
FROM docker.io/rocm/pytorch:rocm7.14.1_ubuntu24.04_py3.12_pytorch_release_2.12.0@sha256:cc9b00f90b85c97b015b040fa55c8d1b404b7cacc6ad57d74ee3451c97508da1

# The build sets this to a PyPI mirror reachable from the build cluster; it is not kept in the image.
ARG PIP_INDEX_URL
ARG DOODLE_COMMIT=1ace006729775883303670a0502e27e2bc879e9f

COPY requirements.txt fetch_src.py /tmp/rc/
RUN python3 /tmp/rc/fetch_src.py tar AMD-AIM/creative-factory-apps ${DOODLE_COMMIT} /tmp/rc/src \
 && mv /tmp/rc/src/apps/doodle /app && chmod 755 /app/start.sh \
 && pip install --no-cache-dir --no-deps -r /tmp/rc/requirements.txt \
 && useradd --uid 10001 --create-home doodle \
 && mkdir -p /models /cache && chown 10001:10001 /models /cache \
 && rm -rf /tmp/rc /root/.cache

ENV MODELS_DIR=/models DOODLE_GPU=0 PORT=7860 PYTHONUNBUFFERED=1 \
    HF_HOME=/cache/hf TORCH_HOME=/cache/torch XDG_CACHE_HOME=/cache/xdg TRITON_CACHE_DIR=/cache/triton \
    TORCHINDUCTOR_CACHE_DIR=/cache/torchinductor MIOPEN_USER_DB_PATH=/cache/miopen MIOPEN_CUSTOM_CACHE_DIR=/cache/miopen

# k8s may run the image as a uid with no /etc/passwd entry; getpass.getuser() (torch uses it for cache paths) then reads USER.
ENV USER=doodle

# Use rocBLAS, not hipBLASLt, for torch matmuls on the W7900D (gfx1100); see images/comfyui/Dockerfile.
# smoke_lib.sh torch_gemm_floor checks it.
ENV TORCH_BLAS_PREFER_HIPBLASLT=0

WORKDIR /app
USER 10001
EXPOSE 7860
CMD ["/app/start.sh"]
