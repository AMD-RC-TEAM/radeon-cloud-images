# Tools for the platform's encrypted archive jobs (infra, not a notebook image): python3 (stdlib only), zstd, gnupg,
# tar and coreutils on alpine 3.20, and nothing that talks to the network. The Job runs it as a non-root user
# (runAsUser 65534, runAsNonRoot, no privilege escalation); there is no USER line because the pipeline's last build
# step runs as root.
FROM docker.io/library/alpine:3.20@sha256:c64c687cbea9300178b30c95835354e34c4e4febc4badfe27102879de0483b5e
# gpg's dependencies pull in gnupg-dirmngr (keyserver/network helper); symmetric and public-key encryption don't need
# it, so its programs are deleted. busybox (alpine's base) still provides network applets (wget, nc, ...) as links to
# /bin/busybox; the image build can't drop links that come from the base layer, so the Job blocks network access instead
# (default-deny NetworkPolicy).
RUN apk add --no-cache python3 zstd gpg gpg-agent tar coreutils \
 && rm -f $(apk info -L gnupg-dirmngr 2>/dev/null | grep -E '(^|/)bin/' | sed 's@^@/@')
