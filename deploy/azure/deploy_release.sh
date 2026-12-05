#!/bin/sh
# Deploy the COMMITTED state of this branch to the Azure VM (no GitHub involved).
#   sh deploy/azure/deploy_release.sh            # from the project root, Git Bash or Linux
# Code: git archive HEAD -> scp -> /opt/machinex/releases/<commit> -> symlink current -> restart.
# The database in /var/lib/machinex is NOT touched (a backup is taken first).
# Rollback: sudo ln -sfn /opt/machinex/releases/<older> /opt/machinex/current && sudo systemctl restart machinex
set -eu
VM="${MACHINEX_VM:-azureuser@135.116.81.235}"
KEY="${MACHINEX_KEY:-$HOME/.ssh/azure_n8n_ed25519}"
REV=$(git rev-parse --short HEAD)
[ -z "$(git status --porcelain)" ] || { echo "commit your changes first (deploys HEAD only)" >&2; exit 1; }
TAR="machinex-$REV.tar.gz"
# autocrlf=false: ship the LF blobs exactly as stored (CRLF would break the shell scripts)
# Bytecode caches tracked since d3adbe3 are not deployed.
git -c core.autocrlf=false archive --format=tar.gz -o "$TAR" HEAD -- . ":(exclude,glob)**/__pycache__/**"
scp -i "$KEY" -q "$TAR" "$VM:/home/azureuser/machinex-upload/"
rm -f "$TAR"
ssh -i "$KEY" "$VM" "set -e
  sudo -u machinex python3 /opt/machinex/current/deploy/azure/machinex_db.py backup /var/lib/machinex/machinex.db /var/lib/machinex/backups 7 2>/dev/null || true
  D=/opt/machinex/releases/$REV
  sudo rm -rf \$D.tmp && sudo mkdir -p \$D.tmp
  sudo tar -xzf /home/azureuser/machinex-upload/$TAR -C \$D.tmp
  sudo chown -R root:root \$D.tmp && sudo chmod -R a+rX,go-w \$D.tmp
  sudo rm -rf \$D && sudo mv \$D.tmp \$D
  sudo ln -sfn \$D /opt/machinex/current
  sudo install -m 644 \$D/deploy/azure/machinex.service \$D/deploy/azure/machinex-backup.service \$D/deploy/azure/machinex-backup.timer /etc/systemd/system/
  sudo install -m 644 \$D/deploy/azure/nginx-machinex.conf /etc/nginx/snippets/machinex.conf
  sudo install -m 644 \$D/deploy/azure/nginx-machinex-proxy.conf /etc/nginx/snippets/machinex-proxy.conf
  sudo install -m 644 \$D/deploy/azure/nginx-machinex-ratelimit.conf /etc/nginx/conf.d/machinex-ratelimit.conf
  sudo install -m 755 \$D/deploy/azure/machinex-passwd /usr/local/sbin/machinex-passwd
  sudo install -m 755 \$D/deploy/azure/machinex-admin /usr/local/sbin/machinex-admin
  sudo systemctl daemon-reload
  sudo nginx -t -q && sudo systemctl reload nginx
  sudo systemctl restart machinex
  sleep 2; systemctl is-active machinex
  python3 \$D/tools/deploy/smoke.py app http://127.0.0.1:8010/ | tail -1
  rm -f /home/azureuser/machinex-upload/$TAR"
echo "deployed $REV"
