# nginx for the platform's gateways and origins. Not a notebook image.
# The pipeline mirrors this exact upstream manifest (linux/amd64) into our registry as library/nginx, digest unchanged; that
# mirror is what the platform manifests pin. The image built from it here (rc/nginx) only exists for the smoke.
FROM docker.io/library/nginx:1.30.9@sha256:3508df23153424cf64ca32ea1a575548c3a3d0a5e4c9172f4f08f7226f548f13
