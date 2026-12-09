#!/usr/bin/env bash
# Create a Debian LXC container for Bookshelf on a Proxmox VE host and install the app in it.
# Run on the Proxmox host as root:
#
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/sgusenba/bookshelf/main/deploy/lxc/create-container.sh)"
#
# Settings (environment variables, all optional):
#   CTID=106  HOSTNAME=bookshelf  STORAGE=local-lvm  TEMPLATE_STORAGE=local  BRIDGE=vmbr0
#   CORES=4  MEMORY=6144  SWAP=1024  DISK=24
#   LOCAL_AI=yes    local image recognition model (Ollama, ~3 GB); LOCAL_AI=no for a small container
#                   (then e.g. CORES=2 MEMORY=2048 DISK=16 is enough)
#   IP=dhcp   or  IP=192.168.1.50/24 GW=192.168.1.1
#   SKIP_INSTALL=1   only create the container
#   BOOKSHELF_ADMIN_PASSWORD=...   initial login password (default: admin)
set -euo pipefail

CTID="${CTID:-$(pvesh get /cluster/nextid)}"
CT_HOSTNAME="${HOSTNAME_CT:-${CT_HOSTNAME:-bookshelf}}"
STORAGE="${STORAGE:-local-lvm}"
TEMPLATE_STORAGE="${TEMPLATE_STORAGE:-local}"
BRIDGE="${BRIDGE:-vmbr0}"
LOCAL_AI="${LOCAL_AI:-yes}"
if [[ $LOCAL_AI == yes ]]; then
  CORES="${CORES:-4}"; MEMORY="${MEMORY:-6144}"; SWAP="${SWAP:-1024}"; DISK="${DISK:-24}"
else
  CORES="${CORES:-2}"; MEMORY="${MEMORY:-2048}"; SWAP="${SWAP:-512}"; DISK="${DISK:-16}"
fi
IP="${IP:-dhcp}"
GW="${GW:-}"
RAW_BASE="${BOOKSHELF_RAW_BASE:-https://raw.githubusercontent.com/sgusenba/bookshelf/main}"

command -v pct >/dev/null || { echo "This script must run on a Proxmox VE host." >&2; exit 1; }
if pct status "$CTID" >/dev/null 2>&1; then
  echo "Container $CTID already exists. Choose another CTID." >&2
  exit 1
fi

echo "==> Finding a Debian template"
pveam update >/dev/null
arch=$(dpkg --print-architecture)
pick() { pveam available --section system | awk '{print $2}' | grep -E "^$1-standard_.*_${arch}\." | sort -V | tail -1; }
template=$(pick debian-13)
[[ -n $template ]] || template=$(pick debian-12)
[[ -n $template ]] || { echo "No Debian template available." >&2; exit 1; }
if ! pveam list "$TEMPLATE_STORAGE" | grep -q "$template"; then
  echo "    downloading $template"
  pveam download "$TEMPLATE_STORAGE" "$template" >/dev/null
fi

net="name=eth0,bridge=$BRIDGE,ip=$IP"
[[ -n $GW ]] && net="$net,gw=$GW"

echo "==> Creating container $CTID ($CT_HOSTNAME): $CORES cores, ${MEMORY} MB RAM, ${DISK} GB disk"
pct create "$CTID" "$TEMPLATE_STORAGE:vztmpl/$template" \
  --hostname "$CT_HOSTNAME" \
  --ostype debian \
  --unprivileged 1 \
  --features nesting=1 \
  --cores "$CORES" \
  --memory "$MEMORY" \
  --swap "$SWAP" \
  --rootfs "$STORAGE:$DISK" \
  --net0 "$net" \
  --onboot 1 \
  --description "Bookshelf – private book catalog (https://github.com/sgusenba/bookshelf)"
pct start "$CTID"

echo "==> Waiting for the network"
for _ in $(seq 1 60); do
  if pct exec "$CTID" -- bash -c 'getent hosts deb.debian.org >/dev/null && ip -4 route | grep -q default'; then
    break
  fi
  sleep 2
done

if [[ ${SKIP_INSTALL:-0} == 1 ]]; then
  echo "Container $CTID is ready (installation skipped)."
  exit 0
fi

echo "==> Installing Bookshelf inside the container"
pct exec "$CTID" -- bash -c "apt-get update -qq && apt-get install -y -qq curl ca-certificates >/dev/null"
pct exec "$CTID" -- env BOOKSHELF_ADMIN_PASSWORD="${BOOKSHELF_ADMIN_PASSWORD:-}" BOOKSHELF_LOCAL_AI="$LOCAL_AI" \
  bash -c "curl -fsSL $RAW_BASE/install.sh -o /root/install-bookshelf.sh && bash /root/install-bookshelf.sh"

ip=$(pct exec "$CTID" -- hostname -I | awk '{print $1}')
echo
echo "Bookshelf is running in container $CTID: https://$ip"
