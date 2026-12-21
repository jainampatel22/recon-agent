#!/usr/bin/env bash
# Install or upgrade recon-agent on a fresh Ubuntu VM (22.04 or 24.04). Run as root from a checkout:
#
#   sudo bash deploy/install.sh            install, or upgrade to this checkout
#   sudo bash deploy/install.sh rollback   switch back to the previous release
#
# Layout:
#   /opt/recon-agent/releases/<time>-<commit>   code, .venv and web build for one release
#   /opt/recon-agent/current                    symlink to the live release
#   /etc/recon-agent/recon.env                  settings and secrets (never overwritten)
#   /var/lib/recon-agent/recon.db               SQLite database; backups/ next to it
#
# An upgrade backs up the database first, switches the symlink, restarts, and checks
# /api/ready. If the check fails it switches back to the previous release on its own.
set -euo pipefail

APP=/opt/recon-agent
ETC=/etc/recon-agent
DATA=/var/lib/recon-agent
SRC="$(cd "$(dirname "$0")/.." && pwd)"

log() { echo "[recon-install] $*"; }
die() { echo "[recon-install] ERROR: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "run as root (sudo)"

api_port() { grep -E '^API_PORT=' "$ETC/recon.env" | cut -d= -f2 || true; }

wait_ready() {
  local port; port="$(api_port)"; port="${port:-8201}"
  for _ in $(seq 1 30); do
    curl -fsS "http://127.0.0.1:$port/api/ready" >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

restart() {
  systemctl daemon-reload
  systemctl restart recon-api recon-web
}

previous_release() {
  local cur; cur="$(readlink -f "$APP/current" || true)"
  ls -1d "$APP"/releases/* 2>/dev/null | grep -v -x "$cur" | tail -n 1
}

rollback() {
  local prev; prev="$(previous_release)"
  [ -n "$prev" ] || die "no previous release to roll back to"
  log "rolling back to $prev"
  ln -sfn "$prev" "$APP/current"
  restart
  wait_ready && log "rollback ok" || die "rolled back but /api/ready still fails: journalctl -u recon-api -n 50"
}

install_packages() {
  log "installing packages"
  apt-get update -q
  apt-get install -y -q python3 python3-venv python3-pip nginx curl ca-certificates git
  if ! command -v node >/dev/null || [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 22 ]; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
    apt-get install -y -q nodejs
  fi
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "need Python 3.11 or newer"
}

setup_user_and_dirs() {
  id recon >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin recon
  install -d -o recon -g recon -m 750 "$DATA" "$DATA/backups" /var/log/recon-agent
  install -d -m 755 "$APP/releases"
  install -d -m 750 -g recon "$ETC"
  if [ ! -f "$ETC/recon.env" ]; then
    install -m 640 -g recon "$SRC/deploy/recon.env.template" "$ETC/recon.env"
    log "wrote $ETC/recon.env from the template; review it (customer, keys, RECON_READ_TOKEN)"
  fi
}

build_release() {
  local rev; rev="$(git -C "$SRC" rev-parse --short HEAD 2>/dev/null || echo nogit)"
  REL="$APP/releases/$(date -u +%Y%m%dT%H%M%SZ)-$rev"
  log "building $REL"
  mkdir -p "$REL"
  tar -C "$SRC" --exclude=.git --exclude=.venv --exclude=var --exclude=web/node_modules --exclude=web/.next -cf - . \
    | tar -C "$REL" -xf -
  python3 -m venv "$REL/.venv"
  "$REL/.venv/bin/pip" install -q -r "$REL/requirements.txt"
  # Same origin behind nginx, so the browser calls /api on this host: build with an empty API URL.
  (cd "$REL/web" && npm ci --no-audit --no-fund && NEXT_STANDALONE=1 NEXT_PUBLIC_API_URL= npm run build)
  cp -r "$REL/web/.next/static" "$REL/web/.next/standalone/.next/static"
  cp -r "$REL/web/public" "$REL/web/.next/standalone/public"
  chown -R root:recon "$REL"
}

install_units() {
  install -m 644 "$SRC/deploy/systemd/recon-api.service" /etc/systemd/system/recon-api.service
  install -m 644 "$SRC/deploy/systemd/recon-web.service" /etc/systemd/system/recon-web.service
  install -m 644 "$SRC/deploy/nginx/recon-agent.conf" /etc/nginx/sites-available/recon-agent
  ln -sfn /etc/nginx/sites-available/recon-agent /etc/nginx/sites-enabled/recon-agent
  rm -f /etc/nginx/sites-enabled/default
  install -m 644 "$SRC/deploy/cron/recon-backup" /etc/cron.d/recon-backup
  nginx -t
  systemctl daemon-reload
  systemctl enable recon-api recon-web nginx
}

backup_before_upgrade() {
  [ -f "$DATA/recon.db" ] || return 0
  log "backing up the database before the upgrade"
  (cd "$APP/current/api" && sudo -u recon "$APP/current/.venv/bin/python" -m recon.backup create \
    --db "$DATA/recon.db" --dir "$DATA/backups" --keep 14)
}

case "${1:-install}" in
  rollback) rollback; exit 0 ;;
  install) ;;
  *) die "usage: install.sh [install|rollback]" ;;
esac

install_packages
setup_user_and_dirs
build_release
install_units
[ -L "$APP/current" ] && backup_before_upgrade
ln -sfn "$REL" "$APP/current"
restart
systemctl reload nginx
if wait_ready; then
  log "release $REL is live. Health: curl -s http://127.0.0.1/api/health"
  ls -1d "$APP"/releases/* | head -n -5 | xargs -r rm -rf   # keep the last 5 releases
else
  log "/api/ready failed on the new release; rolling back"
  journalctl -u recon-api -n 30 --no-pager || true
  rollback
  exit 1
fi
