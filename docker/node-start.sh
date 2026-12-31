#!/bin/sh
# Shares one SSH key through the keys volume, then starts systemd
set -eu
if [ "$(hostname)" = admin ] && [ ! -f /keys/id_ed25519.pub ]; then
    rm -f /keys/new /keys/new.pub
    ssh-keygen -q -t ed25519 -N '' -C tiny-eda -f /keys/new
    # The other nodes wait for the public key, so it comes last and complete
    mv /keys/new /keys/id_ed25519
    mv /keys/new.pub /keys/id_ed25519.pub
fi
until [ -f /keys/id_ed25519.pub ]; do sleep 0.2; done
ssh-keygen -A >/dev/null
install -d -m 700 /root/.ssh
install -m 600 /keys/id_ed25519.pub /root/.ssh/authorized_keys
exec /sbin/init
