# Tools for the platform's encrypted archive jobs (infra, not a notebook image): python3 (stdlib only), zstd, gnupg,
# tar and coreutils on alpine 3.20, and nothing that talks to the network. The Job runs it as a non-root user
# (runAsUser 65534, runAsNonRoot, no privilege escalation); there is no USER line because the pipeline's last build
# step runs as root.
FROM docker.io/library/alpine:3.20@sha256:c64c687cbea9300178b30c95835354e34c4e4febc4badfe27102879de0483b5e
# gpg's dependencies pull in gnupg-dirmngr (keyserver/network helper); symmetric encryption doesn't need it, so its
# programs are deleted. busybox (alpine's base) links network applets (wget, nc, ...); those links are removed too,
# so no network client is on PATH.
# `busybox wget` still exists inside the busybox binary: the Job should also run without network access.
RUN apk add --no-cache python3 zstd gpg gpg-agent tar coreutils \
 && rm -f $(apk info -L gnupg-dirmngr 2>/dev/null | grep -E '(^|/)bin/' | sed 's@^@/@') \
 && for a in wget nc nslookup ftpget ftpput telnet ssl_client udhcpc ntpd traceroute ping ping6 ifconfig ip route; do \
      p=$(command -v "$a" || true); if [ -n "$p" ] && [ -L "$p" ]; then rm -f "$p"; fi; done
