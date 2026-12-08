# Shared runtime for the AI Academy notebooks validated on Radeon Cloud CN.
FROM crpi-ygzb1jbfyj9pjrm6.cn-shenzhen.personal.cr.aliyuncs.com/images_hana/ai-academy_in_radeon-cloud:vllm-openai-rocm-v0.26.0-bash-20261020@sha256:48c99f242fe95b95d8ba70613424ad79be1fc1e9a8fedc70a2882eff76c3e65a

# Select rocBLAS for the W7900D FP32 exercises.
ENV TORCH_BLAS_PREFER_HIPBLASLT=0

COPY check_image_content.py /usr/local/libexec/ai-academy/check_image_content.py

# Radeon Cloud generates a fresh set of SSH host keys for each instance.
RUN rm -f /etc/ssh/ssh_host_*_key /etc/ssh/ssh_host_*_key.pub
