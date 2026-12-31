FROM nixos/nix@sha256:c6d705b3a31501522d4492c4c136d785618a593ea0f30a6be1cbf3e5d8e0fc90 AS tools
COPY docker/eda.nix /eda.nix
RUN nix-build /eda.nix -o /eda
# The store paths hold a hash of each tool and its inputs, so this file identifies the toolchain
RUN mkdir -p /out/nix/store /out/opt \
    && cp -a $(nix-store -qR /eda) /out/nix/store/ \
    && ln -s "$(readlink /eda)" /out/opt/eda \
    && nix-store -q --references "$(readlink /eda)" | sort > /out/opt/eda-tools.txt

FROM debian:trixie-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        systemd systemd-sysv dbus openssh-server openssh-client python3 ca-certificates curl procps git \
    && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* \
    && systemctl mask systemd-logind.service systemd-modules-load.service getty.target console-getty.service \
    && useradd --create-home --uid 1000 --shell /bin/bash eda
COPY --from=tools /out/ /
COPY docker/node-start.sh /usr/local/bin/node-start
ENV PATH=/opt/eda/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
STOPSIGNAL SIGRTMIN+3
CMD ["/usr/local/bin/node-start"]
