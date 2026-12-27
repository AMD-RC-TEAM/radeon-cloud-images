# Tools for the platform's encrypted archive jobs (infra, not a notebook image): python3 (stdlib only), zstd, gnupg,
# tar and coreutils on alpine 3.20, and nothing that talks to the network. It runs as uid 65534 (nobody) by default,
# with HOME and GNUPGHOME under /tmp, so gpg has a writable homedir (it creates GNUPGHOME 0700 on first use); the Job
# also sets runAsUser 65534, runAsNonRoot and no privilege escalation.
FROM docker.io/library/alpine:3.20.10@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc
# gpg's dependencies pull in gnupg-dirmngr (keyserver/network helper, incl. libexec/dirmngr_ldap); symmetric and
# public-key encryption don't need it, so all of its files are deleted. busybox (alpine's base) still provides network applets (wget, nc, ...) as links to
# /bin/busybox; the image build can't drop links that come from the base layer, so the Job blocks network access instead
# (default-deny NetworkPolicy).
RUN apk add --no-cache python3 zstd gpg gpg-agent tar coreutils \
 && rm -f $(apk info -L gnupg-dirmngr 2>/dev/null | grep -vE '^gnupg-dirmngr|^$' | sed 's@^@/@') \
 && ! ls /usr/bin/dirmngr /usr/libexec/gnupg/dirmngr_ldap /usr/libexec/dirmngr_ldap 2>/dev/null | grep -q .

ENV HOME=/tmp GNUPGHOME=/tmp/.gnupg
USER 65534:65534
