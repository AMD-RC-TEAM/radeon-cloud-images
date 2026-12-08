# Build recipe for the AI Academy base image

The AI Academy team built the Linux/amd64 image with Docker on a Radeon PRO W7900D build host and pushed it to Aliyun. Radeon Cloud CN notebook sessions used the published image as input. Both builds below used Dockerfiles.

**Runtime build.** The October 13 build started from `docker.io/vllm/vllm-openai-rocm@sha256:5709fafe47123becb2f5e61c32d0b97beff1a629bb40bb753c15464f69a97a18`, fetched through a mirror at that digest. It added OpenSSH, JupyterLab, the Python kernel and widgets. The resulting manifest was `sha256:9e42756926d6709955501f1a9fbb1faf9d3c7a2895b1ed1b99619725ac30aa36`.

```dockerfile
ARG BASE_IMAGE=vllm/vllm-openai-rocm@sha256:5709fafe47123becb2f5e61c32d0b97beff1a629bb40bb753c15464f69a97a18
FROM ${BASE_IMAGE}
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-server \
    && rm -rf /var/lib/apt/lists/*
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
RUN python3 -m pip install --no-cache-dir jupyterlab ipykernel ipywidgets
WORKDIR /workspace
EXPOSE 8888 22
ENTRYPOINT []
CMD []
```

**Aliyun release.** On October 20, a second build used the local tag for the October 13 manifest and set the Jupyter terminal shell. The ordered filesystem layers matched the first build. The release tag `vllm-openai-rocm-v0.26.0-bash-20261020` resolves to `sha256:48c99f242fe95b95d8ba70613424ad79be1fc1e9a8fedc70a2882eff76c3e65a`. The catalog Dockerfile pins this digest because the original package installations used the versions available on the build date. [Catalog Dockerfile](../images/ai-academy/Dockerfile)

```dockerfile
FROM radeon-cloud-notebooks:vllm-rocm-0.26.0-20261013-02
ENV SHELL=/bin/bash
```
