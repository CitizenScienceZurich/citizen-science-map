#!/bin/bash
# Prepares a fresh Ubuntu 24.04 VM (Lightsail, Switch Cloud, any VPS) to host an instance of the map.
# Idempotent: running it again changes nothing that is already in place.
#
#   sudo SCP_DOMAIN=map.example.org \
#        SCP_SSH_KEY="ssh-ed25519 AAAA… you@laptop" \
#        SCP_AUTH_USER=preview SCP_AUTH_PASSWORD='…' \
#        SCP_ACME_EMAIL=admin@example.org \
#        bash setup_server.sh
#
# Variables:
#   SCP_DOMAIN         required   public host name served by nginx (DNS A record must point here for TLS)
#   SCP_DOMAIN_ALIASES optional   more host names for the same site, space-separated (e.g. a legacy name); same certificate
#   SCP_SSH_KEY        first run  public key allowed to log in as the service user (deploy scripts use it)
#   SCP_AUTH           optional   "on" (default) = HTTP basic auth on the whole site; "off" = public site
#   SCP_AUTH_USER/_PASSWORD       credentials for basic auth; needed only when the password file does not exist yet
#   SCP_ADMIN_USER/_PASSWORD      optional   first account of the admin view (/admin/); more with infra/admin_user.sh
#   SCP_ADMIN_PORT     optional   local port of the admin backend, default 8765
#   SCP_ACME_EMAIL     optional   address given to Let's Encrypt for expiry notices (none if empty)
#   SCP_TLS            optional   "on" (default) = obtain a certificate; "off" = HTTP only (DNS not ready yet)
#   SCP_USER           optional   service user, default "scp"
#
# What it does NOT do (on purpose): install the application (deploiement/deployer.sh --installation does, and it
# requires ~/scp and ~/scp-harvest to be empty), or switch the daily runs on (admin view, « Automatic updates »).
set -euo pipefail

[ "$(id -u)" = "0" ] || { echo "run as root (sudo)" >&2; exit 1; }
: "${SCP_DOMAIN:?SCP_DOMAIN is required (e.g. map.example.org)}"
SCP_USER="${SCP_USER:-scp}"
SCP_AUTH="${SCP_AUTH:-on}"
SCP_TLS="${SCP_TLS:-on}"
HOME_DIR="/home/$SCP_USER"
HTPASSWD="/etc/nginx/scp.htpasswd"
ADMIN_HTPASSWD="/etc/nginx/scp-admin.htpasswd"     # accounts of the admin view, separate from the site's
SCP_ADMIN_PORT="${SCP_ADMIN_PORT:-8765}"
case "$SCP_ADMIN_PORT" in *[!0-9]*|"") echo "SCP_ADMIN_PORT must be a number" >&2; exit 1 ;; esac
ACME_ROOT="/var/www/letsencrypt"
SITE_CONF="/etc/nginx/sites-available/scp"
LE_LIVE="/etc/letsencrypt/live/$SCP_DOMAIN"
SCP_DOMAIN_ALIASES="${SCP_DOMAIN_ALIASES:-}"
case "$SCP_DOMAIN$SCP_DOMAIN_ALIASES" in *[!A-Za-z0-9.\ -]*) echo "SCP_DOMAIN(_ALIASES) contain invalid characters" >&2; exit 1 ;; esac
case "$SCP_DOMAIN" in *" "*) echo "SCP_DOMAIN: one name (more go in SCP_DOMAIN_ALIASES)" >&2; exit 1 ;; esac
NAMES="$SCP_DOMAIN $SCP_DOMAIN_ALIASES"

step() { echo; echo "== $*"; }

step "packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
# python3 (3.12 on 24.04): pipeline, stdlib only. util-linux: flock. procps: pgrep. Deploy needs tar, gzip, sha256sum.
apt-get install -y -qq nginx certbot python3 cron git util-linux procps openssl tar gzip coreutils unattended-upgrades >/dev/null
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

# Time zone of the institution (instance.toml [instance] timezone): SCP_TIMEZONE=<zone> bash setup_server.sh
TZ_INSTANCE="${SCP_TIMEZONE:-Europe/Zurich}"
step "timezone $TZ_INSTANCE (cron at 05:00 local; deploiement/commun.sh assumes these windows)"
if [ "$(timedatectl show -p Timezone --value)" != "$TZ_INSTANCE" ]; then
  timedatectl set-timezone "$TZ_INSTANCE"
  systemctl restart cron
fi

step "swap (2 GB, the build holds the whole data set in memory)"
if ! swapon --show=NAME --noheadings | grep -q '^/swapfile$'; then
  [ -f /swapfile ] || { fallocate -l 2G /swapfile; chmod 600 /swapfile; mkswap /swapfile >/dev/null; }
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

step "service user $SCP_USER"
id "$SCP_USER" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$SCP_USER"
chmod 711 "$HOME_DIR"                       # nginx may traverse to ~/scp, but cannot list the home folder
install -d -m 700 -o "$SCP_USER" -g "$SCP_USER" "$HOME_DIR/.ssh"
touch "$HOME_DIR/.ssh/authorized_keys"
chown "$SCP_USER:$SCP_USER" "$HOME_DIR/.ssh/authorized_keys"; chmod 600 "$HOME_DIR/.ssh/authorized_keys"
if [ -n "${SCP_SSH_KEY:-}" ] && ! grep -qxF "$SCP_SSH_KEY" "$HOME_DIR/.ssh/authorized_keys"; then
  echo "$SCP_SSH_KEY" >> "$HOME_DIR/.ssh/authorized_keys"
fi
[ -s "$HOME_DIR/.ssh/authorized_keys" ] || echo "   warning: no SSH key for $SCP_USER yet (set SCP_SSH_KEY and run again)"
# Empty served folder: lets nginx start; deployer.sh --installation accepts empty folders.
install -d -m 755 -o "$SCP_USER" -g "$SCP_USER" "$HOME_DIR/scp"

step "ssh: keys only, no root login"
cat > /etc/ssh/sshd_config.d/50-scp.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sshd -t
systemctl try-reload-or-restart ssh        # 24.04: ssh.service is socket-activated and may be inactive

step "crontab of $SCP_USER (always active; the runs happen only once switched on in the admin view)"
# The two lines call the scripts with --cron: they exit at once unless data/<id>/schedule.on exists, which the admin
# view writes (« Automatic updates »). Older crontabs (lines commented out, or active without --cron) are rewritten;
# an already active schedule stays on (flag written). Other lines (MAILTO…) are kept.
CURRENT=$(crontab -u "$SCP_USER" -l 2>/dev/null || true)
INST_ID=$(cat "$HOME_DIR/.instance" 2>/dev/null || true)
if echo "$CURRENT" | grep -Eq '^[0-9].*run_daily_vm\.sh *$' && [ -n "$INST_ID" ]; then
  install -d -o "$SCP_USER" -g "$SCP_USER" "$HOME_DIR/data/$INST_ID"
  [ -f "$HOME_DIR/data/$INST_ID/schedule.on" ] || \
    { echo '{"since": "'"$(date -Iseconds)"'", "by": "setup_server.sh"}' > "$HOME_DIR/data/$INST_ID/schedule.on"; chown "$SCP_USER:$SCP_USER" "$HOME_DIR/data/$INST_ID/schedule.on"; }
fi
{ echo "$CURRENT" | grep -Ev 'run_(daily|snapshots)_vm\.sh|^# Map pipeline|^# For email alerts' | grep -v '^$' || true
  cat <<EOF
# Map pipeline (README § 3). Runs only while « Automatic updates » is on in the admin view.
# For email alerts: MAILTO=… and SCP_ALERTES_COURRIEL=1 above these lines (needs an MTA, e.g. msmtp).
0 5 * * *  /bin/bash $HOME_DIR/scp-harvest/run_daily_vm.sh --cron
30 3 * * 0 /bin/bash $HOME_DIR/scp-harvest/run_snapshots_vm.sh --cron
EOF
} | crontab -u "$SCP_USER" -

step "basic auth ($SCP_AUTH)"
if [ "$SCP_AUTH" = "on" ] && [ ! -s "$HTPASSWD" ]; then
  : "${SCP_AUTH_USER:?SCP_AUTH_USER is required while SCP_AUTH=on and $HTPASSWD does not exist}"
  : "${SCP_AUTH_PASSWORD:?SCP_AUTH_PASSWORD is required while SCP_AUTH=on and $HTPASSWD does not exist}"
  printf '%s:%s\n' "$SCP_AUTH_USER" "$(openssl passwd -apr1 "$SCP_AUTH_PASSWORD")" > "$HTPASSWD"
  chown root:www-data "$HTPASSWD"; chmod 640 "$HTPASSWD"
fi
AUTH_LINES=""
if [ "$SCP_AUTH" = "on" ]; then
  AUTH_LINES="auth_basic \"Preview\";
    auth_basic_user_file $HTPASSWD;"
fi

step "admin view accounts ($ADMIN_HTPASSWD)"
if [ ! -s "$ADMIN_HTPASSWD" ] && [ -n "${SCP_ADMIN_USER:-}" ]; then
  : "${SCP_ADMIN_PASSWORD:?SCP_ADMIN_PASSWORD is required with SCP_ADMIN_USER}"
  case "$SCP_ADMIN_USER" in *[!A-Za-z0-9._-]*) echo "SCP_ADMIN_USER: letters, digits, . _ - only" >&2; exit 1 ;; esac
  printf '%s:%s\n' "$SCP_ADMIN_USER" "$(openssl passwd -apr1 "$SCP_ADMIN_PASSWORD")" > "$ADMIN_HTPASSWD"
fi
touch "$ADMIN_HTPASSWD"; chown root:www-data "$ADMIN_HTPASSWD"; chmod 640 "$ADMIN_HTPASSWD"
[ -s "$ADMIN_HTPASSWD" ] || echo "   no admin account yet: /admin/ refuses everyone (add one with infra/admin_user.sh)"

step "admin view service (scp-admin.service, 127.0.0.1:$SCP_ADMIN_PORT)"
cat > /etc/systemd/system/scp-admin.service <<EOF
# Managed by infra/setup_server.sh. Backend of the admin view (scp-harvest/admin_server.py); nginx asks the password.
[Unit]
Description=Admin view of the map
After=network.target
ConditionPathExists=$HOME_DIR/scp-harvest/admin_server.py

[Service]
User=$SCP_USER
Group=$SCP_USER
WorkingDirectory=$HOME_DIR/scp-harvest
ExecStart=/usr/bin/python3 $HOME_DIR/scp-harvest/admin_server.py --port $SCP_ADMIN_PORT
Environment=PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
Restart=on-failure
RestartSec=5
# Runs started from the admin view are detached: a restart (deployment) must not stop them.
KillMode=process
NoNewPrivileges=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
EOF
# The deployment (service user over ssh) restarts it after sending new code, and nothing else.
echo "$SCP_USER ALL=(root) NOPASSWD: /usr/bin/systemctl restart scp-admin.service" > /etc/sudoers.d/scp-admin
chmod 440 /etc/sudoers.d/scp-admin
visudo -cq -f /etc/sudoers.d/scp-admin
systemctl daemon-reload
systemctl enable scp-admin.service >/dev/null 2>&1
if [ -f "$HOME_DIR/scp-harvest/admin_server.py" ]; then systemctl restart scp-admin.service; fi

# The admin view, only over HTTPS (its password would travel in clear otherwise). nginx sets X-Remote-User itself,
# so a value sent by the browser never reaches the backend.
admin_body() {
  if [ "$1" != "https" ]; then echo "    location ^~ /admin/ { return 403; }"; return; fi
  cat <<EOF
    location ^~ /admin/api/ {
        limit_req zone=scp_admin burst=60 nodelay;
        auth_basic "Admin";
        auth_basic_user_file $ADMIN_HTPASSWD;
        proxy_pass http://127.0.0.1:$SCP_ADMIN_PORT;
        proxy_set_header X-Remote-User \$remote_user;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Host \$host;
        proxy_read_timeout 600s;
        client_max_body_size 10m;
        add_header Cache-Control "no-store" always;
        add_header X-Content-Type-Options nosniff always;
    }
    location ^~ /admin/ {
        limit_req zone=scp_admin burst=60 nodelay;
        alias $HOME_DIR/admin/;
        index index.html;
        auth_basic "Admin";
        auth_basic_user_file $ADMIN_HTPASSWD;
        add_header Cache-Control "no-cache" always;
        add_header X-Content-Type-Options nosniff always;
        add_header X-Frame-Options DENY always;
        add_header Referrer-Policy same-origin always;
        add_header Content-Security-Policy "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'" always;
    }
EOF
}

# The served part of the site: identical over HTTP (before TLS) and HTTPS.
site_body() {
  admin_body "$1"
  cat <<EOF
    root $HOME_DIR/scp;
    index index.html;
    autoindex off;
    $AUTH_LINES
    add_header Cache-Control \$scp_cache_control always;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;
    location ~ /\. { deny all; }
    location / { try_files \$uri \$uri/ =404; }
EOF
}

write_nginx() {   # $1 = "http" (no certificate yet) or "https"
  {
    cat <<EOF
# Managed by infra/setup_server.sh — edits are overwritten on the next run.
# index.html and data/*.json change every day: always revalidate. app.js/style.css carry ?v=… (README § 5).
# Admin view: about one request a second per address (a reviewer stays far below; password guessing is slowed down).
limit_req_zone \$binary_remote_addr zone=scp_admin:1m rate=60r/m;
limit_req_status 429;

map \$uri \$scp_cache_control {
    default            "public, max-age=3600";
    ~^/data/           "no-cache";
    ~^/(index\.html)?\$ "no-cache";
}

server {
    listen 80;
    listen [::]:80;
    server_name $NAMES;
    location ^~ /.well-known/acme-challenge/ { root $ACME_ROOT; auth_basic off; }
EOF
    if [ "$1" = "https" ]; then
      cat <<EOF
    location / { return 301 https://\$host\$request_uri; }
}

server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name $NAMES;
    ssl_certificate     $LE_LIVE/fullchain.pem;
    ssl_certificate_key $LE_LIVE/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:scp_ssl:10m;
EOF
    fi
    site_body "$1"
    echo "}"
  } > "$SITE_CONF"
  ln -sf "$SITE_CONF" /etc/nginx/sites-enabled/scp
  rm -f /etc/nginx/sites-enabled/default
  nginx -t -q
  systemctl reload nginx
}

step "nginx"
install -d -m 755 "$ACME_ROOT"
systemctl enable --now nginx >/dev/null
if [ -f "$LE_LIVE/fullchain.pem" ]; then write_nginx https; else write_nginx http; fi

step "TLS certificate ($SCP_TLS)"
cert_has_all_names() {   # the current certificate covers every name of NAMES
  local san n; san=$(openssl x509 -in "$LE_LIVE/fullchain.pem" -noout -ext subjectAltName 2>/dev/null) || return 1
  for n in $NAMES; do echo "$san" | grep -q "DNS:$n\(,\|\$\)" || return 1; done
}
if [ "$SCP_TLS" = "on" ] && ! cert_has_all_names; then
  if [ -n "${SCP_ACME_EMAIL:-}" ]; then MAIL_OPT=(-m "$SCP_ACME_EMAIL"); else MAIL_OPT=(--register-unsafely-without-email); fi
  D_OPT=(); for n in $NAMES; do D_OPT+=(-d "$n"); done
  # --cert-name keeps the certificate under $SCP_DOMAIN; --expand adds new names to an existing one
  if certbot certonly --webroot -w "$ACME_ROOT" --cert-name "$SCP_DOMAIN" --expand "${D_OPT[@]}" --non-interactive --agree-tos "${MAIL_OPT[@]}" \
       --deploy-hook "systemctl reload nginx"; then
    write_nginx https
  else
    echo "   certificate NOT obtained or extended: do $NAMES resolve to this server's IP, and is port 80 open?"
    echo "   The site is served over HTTP for now; run this script again once DNS is in place."
  fi
fi
# certbot's systemd timer renews automatically; the deploy hook reloads nginx.

step "done"
echo "   served folder : $HOME_DIR/scp   (empty until deploiement/deployer.sh --installation)"
echo "   basic auth    : $SCP_AUTH"
echo "   admin view    : /admin/, HTTPS only, $(grep -c . "$ADMIN_HTPASSWD" || true) account(s) (infra/admin_user.sh)"
if [ -f "$LE_LIVE/fullchain.pem" ]; then echo "   URL           : https://$SCP_DOMAIN/"; else echo "   URL           : http://$SCP_DOMAIN/ (no certificate yet)"; fi
echo "   next          : on your workstation, deploiement/config.env with SCP_SERVEUR=$SCP_USER@$SCP_DOMAIN, SCP_RACINE=., SCP_URL=https://$SCP_DOMAIN/"
