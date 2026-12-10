FROM docker.io/vllm/vllm-openai-rocm:v0.26.0@sha256:5709fafe47123becb2f5e61c32d0b97beff1a629bb40bb753c15464f69a97a18

# OpenSSH for Radeon Cloud access and debugging.
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-server \
    && rm -f /etc/ssh/ssh_host_* \
    && rm -rf /var/lib/apt/lists/*

# Pin Jupyter for notebook launch while preserving the base Python packages.
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
RUN python3 -m pip freeze --all > /opt/pip-freeze-before.txt \
    && python3 -m pip --disable-pip-version-check list --format=freeze > /opt/pip-versions-before.txt \
    && python3 -m pip install --disable-pip-version-check --no-cache-dir \
        -c /opt/pip-versions-before.txt \
        'jupyter-server==2.21.1' 'jupyterlab==4.6.7' 'ipykernel==7.4.0' 'ipywidgets==8.1.9'
COPY check_image_content.py /usr/local/libexec/ai-academy/check_image_content.py

# Basic settings and startup reset for local validation; Radeon Cloud manages runtime settings.
ENV SHELL=/bin/bash
WORKDIR /workspace
EXPOSE 8888 22
ENTRYPOINT []
CMD []
