# llama.cpp OpenAI-compatible server (llama-server) for Token Factory, built for the Radeon PRO W7900D (gfx1100).
# Infra serving image, not a notebook image. The model is not in the image: it is mounted read-only from the node's
# local NVMe, and MODEL points at the GGUF file. First use: Qwen4-35B-A3B (serving spec from radeon-engine5).
FROM docker.io/rocm/dev-ubuntu-24.04:7.2.4-complete@sha256:92f309c51b52cef8762867848f1529dee821624f23cd5df38455e819538f762f

ARG APT_MIRROR=mirrors.aliyun.com
ARG LLAMA_CPP_COMMIT=59b716523f1ba73be12a9f0f51eb4c072b7fa523

COPY fetch_src.py tf-serve /tmp/rc/
# Build only llama-server, as validated (HIP, gfx1100, no curl, no extra FA kernels), then drop the toolchain and the
# source; the server binary and its shared libraries stay in /opt/llama.cpp (curl stays for health checks).
RUN sed -i -e "s@//[a-z.]*archive.ubuntu.com@//${APT_MIRROR}@g" -e "s@//security.ubuntu.com@//${APT_MIRROR}@g" \
        /etc/apt/sources.list.d/ubuntu.sources 2>/dev/null || true; \
    DEBIAN_FRONTEND=noninteractive apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends cmake ninja-build git curl && \
    python3 /tmp/rc/fetch_src.py tar ggml-org/llama.cpp ${LLAMA_CPP_COMMIT} /tmp/llama.cpp && \
    cmake -S /tmp/llama.cpp -B /tmp/llama.cpp/build -G Ninja -DGGML_HIP=ON -DAMDGPU_TARGETS=gfx1100 \
        -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DCMAKE_HIP_COMPILER="$(hipconfig -l)/clang" \
        -DCMAKE_INSTALL_PREFIX=/opt/llama.cpp && \
    cmake --build /tmp/llama.cpp/build --target llama-server -j"$(nproc)" && \
    mkdir -p /opt/llama.cpp/bin /opt/llama.cpp/lib && \
    cp /tmp/llama.cpp/build/bin/llama-server /opt/llama.cpp/bin/ && \
    find /tmp/llama.cpp/build -name '*.so*' -exec cp -P {} /opt/llama.cpp/lib/ \; && \
    printf '%s\n' "${LLAMA_CPP_COMMIT}" > /opt/llama.cpp/COMMIT && \
    install -m 755 /tmp/rc/tf-serve /usr/local/bin/tf-serve && \
    apt-get purge -y cmake ninja-build git && apt-get autoremove -y && \
    rm -rf /tmp/llama.cpp /tmp/rc /var/lib/apt/lists/* /root/.cache

ENV PATH=/opt/llama.cpp/bin:${PATH} \
    LD_LIBRARY_PATH=/opt/llama.cpp/lib:${LD_LIBRARY_PATH} \
    HSA_DISABLE_COREDUMP_ON_EXCEPTION=1 \
    MODEL=/models/qwen4-35b-a3b/Qwen4-35B-A3B-Q8_0.gguf \
    MODEL_ALIAS=Qwen4-35B-A3B-Radeon \
    LLAMA_PORT=8000 \
    LLAMA_CTX=131072 \
    LLAMA_PARALLEL=4
EXPOSE 8000
CMD ["tf-serve"]
