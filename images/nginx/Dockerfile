# nginx for the platform's gateways and origins. Not a notebook image.
# The pipeline mirrors this exact upstream manifest (linux/amd64) into our registry as library/nginx, digest unchanged; that
# mirror is what the platform manifests pin. The image built from it here (rc/nginx) only exists for the smoke.
FROM docker.io/library/nginx:1.30.8@sha256:755983e0e0e568e4c86297cc91485d7a6f9fb73e42d8a19cdba3eac9e8b8cfc9
