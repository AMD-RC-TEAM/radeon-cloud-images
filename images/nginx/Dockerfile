# nginx for the platform's gateways and origins. Not a notebook image.
# The pipeline mirrors this exact upstream manifest (linux/amd64) into our registry as library/nginx, digest unchanged; that
# mirror is what the platform manifests pin. The image built from it here (rc/nginx) only exists for the smoke.
FROM docker.io/library/nginx:1.30.8@sha256:5fa52b9493ccae58b850274d6dcd64e4ec8cf6ab3d2db3120a3ea28aa01aef2a

# CI probe only (A2-20261217-26): never merged.
LABEL org.radeon-cloud.ci-probe="pull-switch-20261223-after-keydrop"
