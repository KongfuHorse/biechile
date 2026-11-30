#!/bin/bash
# One-time (and safe to re-run) setup of the biechile web server (Ubuntu 24.04, 1 core / 1 GB).
# Run from GitHub Actions (.github/workflows/vps.yml) as root over SSH. It does not touch DNS,
# so the live site keeps running on GitHub Pages until the domain is pointed here.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
step() { echo; echo "== $*"; }

step "swap (1 GB, the server has no swap and only 1 GB of memory)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
fi
grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

step "packages"
apt-get update -q
apt-get -y -q -o Dpkg::Options::=--force-confold upgrade
apt-get -y -q install caddy ufw unattended-upgrades rsync

step "automatic security updates"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
CONF

step "firewall: only SSH, HTTP and HTTPS"
ufw allow OpenSSH >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null
ufw status | sed -n '1,12p'

step "SSH: keys only, no passwords"
# files in sshd_config.d are read in name order and the first value wins, so 10- beats the 50-cloud-init file
cat > /etc/ssh/sshd_config.d/10-biechile.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
CONF
mkdir -p /run/sshd            # Ubuntu 24.04 starts sshd per connection (ssh.socket); the check needs this folder
sshd -t
systemctl reload ssh 2>/dev/null || true   # with socket activation each new login reads the new settings anyway
sshd -T | grep -E '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '

step "web server"
mkdir -p /var/www/biechile
install -m 644 /tmp/biechile-Caddyfile /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl enable --now caddy
systemctl reload caddy
systemctl is-active caddy

step "done"
free -m; df -h /
