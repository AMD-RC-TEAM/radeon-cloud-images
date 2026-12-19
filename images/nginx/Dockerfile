# nginx for the platform's gateways and origins. Not a notebook image.
# The pipeline mirrors this exact upstream manifest (linux/amd64) into our registry as library/nginx, digest unchanged; that
# mirror is what the platform manifests pin. The image built from it here (rc/nginx) only exists for the smoke.
FROM docker.io/library/nginx:1.30.9@sha256:c499daa883f92e2f886d62c5b77b4ed276616f4daa180ad7e186105ebf3dd033
