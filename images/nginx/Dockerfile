# nginx for the platform's gateways and origins. Not a notebook image.
# The pipeline mirrors this exact upstream manifest (linux/amd64) into our registry as library/nginx, digest unchanged; that
# mirror is what the platform manifests pin. The image built from it here (rc/nginx) only exists for the smoke.
FROM docker.io/library/nginx:1.30.9@sha256:2ece2c0e9b7e6585b9877609bb3d843d8fd336abc61a05b5b11661e313fdc442
