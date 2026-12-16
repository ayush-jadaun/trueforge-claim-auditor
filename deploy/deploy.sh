#!/usr/bin/env bash
# Deploy BimaAudit to one Azure VM (Terraform) running the Docker Compose stack behind Caddy (HTTPS + password).
#   ./deploy/deploy.sh infra   create/update the VM (needs `az login`)
#   ./deploy/deploy.sh push    ship the committed code + your .env, start the stack, configure Caddy
#                              DOMAIN=bimaaudit.example.com ./deploy/deploy.sh push  also serves your own domain
#                              (DNS A record -> the VM's IP, "DNS only" on Cloudflare); remembered in .secrets/domain
#                              also installs the autodeploy timer (deploy/autodeploy.sh): green commits on main
#                              redeploy themselves; pause with: touch /opt/bimaaudit/PAUSE on the VM
#   ./deploy/deploy.sh info    print the URL and the login
#   ./deploy/deploy.sh down    destroy every Azure resource this created
# Secrets (SSH key, site password) live in deploy/.secrets/ (git-ignored). API keys travel only over SSH.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
TF="deploy/terraform"
SECRETS="deploy/.secrets"
USER_NAME="bimaaudit"
mkdir -p "$SECRETS"

tfout() { terraform -chdir="$TF" output -raw "$1"; }

ensure_secrets() {
  [ -f "$SECRETS/id_ed25519" ] || ssh-keygen -q -t ed25519 -N "" -C "bimaaudit-deploy" -f "$SECRETS/id_ed25519"
  if [ ! -f "$SECRETS/password" ]; then
    LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20 >"$SECRETS/password"
  fi
}

ssh_vm() {
  ssh -i "$SECRETS/id_ed25519" -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$SECRETS/known_hosts" \
    "$(tfout admin_username)@$(tfout fqdn)" "$@"
}

case "${1:-}" in
  infra)
    ensure_secrets
    sub=$(az account show --query id -o tsv)
    myip=$(curl -fsS https://api.ipify.org)
    terraform -chdir="$TF" init -input=false -upgrade >/dev/null
    terraform -chdir="$TF" apply -input=false \
      -var "subscription_id=$sub" -var "admin_cidrs=[\"$myip/32\"]"
    echo "VM ready: $(tfout fqdn). Next: ./deploy/deploy.sh push"
    ;;

  push)
    ensure_secrets
    fqdn=$(tfout fqdn)
    [ -n "${DOMAIN:-}" ] && echo "$DOMAIN" >"$SECRETS/domain"
    domain=$(cat "$SECRETS/domain" 2>/dev/null || true)
    primary=${domain:-$fqdn}
    hosts=$fqdn
    origins=https://$fqdn
    if [ -n "$domain" ]; then
      hosts="$domain, $fqdn"
      origins="https://$domain,https://$fqdn"
      ip=$(tfout public_ip)
      resolved=$(nslookup -type=A "$domain" 8.8.8.8 2>/dev/null | awk '/^Address/ && !/#53/ {print $2}' | grep -v '^8\.8\.8\.8$' | head -1)
      [ "$resolved" = "$ip" ] || echo "warning: $domain resolves to '${resolved:-nothing}', not $ip yet; its certificate will be issued once DNS points here"
    fi
    [ -f .env ] || { echo "missing .env (model keys)"; exit 1; }
    [ -z "$(git status --porcelain -- . ':!deploy/.secrets')" ] || echo "note: uncommitted changes are NOT shipped (git archive HEAD)"
    echo "waiting for cloud-init on $fqdn ..."
    until ssh_vm "test -f /var/lib/cloud/instance/bimaaudit-ready" 2>/dev/null; do sleep 10; done

    # Code: exactly the committed tree. .env: yours plus the deployment's public addresses.
    git archive --format=tar.gz -o "$SECRETS/app.tar.gz" HEAD
    { cat .env; echo
      echo "LAUNCHER_ALLOWED_ORIGINS=$origins"
      echo "TRUEFORGE_PUBLIC_URL=https://$primary:8443"
    } >"$SECRETS/app.env"
    echo "waiting for cloud-init done; hashing the site password on the VM (Caddy is installed there)"
    hash=$(ssh_vm "caddy hash-password --plaintext '$(cat "$SECRETS/password")'")
    tf_hosts=$(echo "$hosts" | sed 's/, /:8443, /g'):8443
    sed -e "s|__HOSTS_8443__|$tf_hosts|g" -e "s|__HOSTS__|$hosts|g" -e "s|__USER__|$USER_NAME|g" -e "s|__HASH__|$hash|g" \
      deploy/Caddyfile >"$SECRETS/Caddyfile"
    git rev-parse HEAD >"$SECRETS/deployed-sha"  # autodeploy.sh skips main until it moves past this

    scp -i "$SECRETS/id_ed25519" -o UserKnownHostsFile="$SECRETS/known_hosts" \
      "$SECRETS/app.tar.gz" "$SECRETS/app.env" "$SECRETS/Caddyfile" "$SECRETS/deployed-sha" "$(tfout admin_username)@$fqdn:/opt/bimaaudit/"
    ssh_vm bash -s <<'REMOTE'
set -euo pipefail
cd /opt/bimaaudit
mkdir -p app && tar -xzf app.tar.gz -C app && rm app.tar.gz
mv app.env app/.env && chmod 600 app/.env
mkdir -p app/cases
cd app
sudo docker compose up -d --build
sudo install -m 644 ../Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy || sudo systemctl restart caddy
# Pull-mode CD: redeploy green commits on GitHub main (pause: touch /opt/bimaaudit/PAUSE)
install -m 755 deploy/autodeploy.sh ../autodeploy.sh
sudo install -m 644 deploy/bimaaudit-autodeploy.service deploy/bimaaudit-autodeploy.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now bimaaudit-autodeploy.timer
sudo docker compose ps --format 'table {{.Service}}\t{{.Status}}'
REMOTE
    "$0" info
    ;;

  info)
    fqdn=$(tfout fqdn)
    primary=$(cat "$SECRETS/domain" 2>/dev/null || echo "$fqdn")
    echo "App:        https://$primary   (also https://$fqdn)"
    echo "TrueForge:  https://$primary:8443"
    echo "Login:      $USER_NAME / $(cat "$SECRETS/password")"
    ;;

  down)
    sub=$(az account show --query id -o tsv)
    terraform -chdir="$TF" destroy -input=false -var "subscription_id=$sub" -var 'admin_cidrs=["127.0.0.1/32"]'
    ;;

  *)
    sed -n 2,7p "$0"; exit 1 ;;
esac
