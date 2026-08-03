#!/usr/bin/env bash
set -euo pipefail
NEW=onboard.nexosz.com
EMAIL=isikjandev@gmail.com
B=/home/frappe/frappe-bench
FR(){ sudo -u frappe -H bash -c 'export PATH=/home/frappe/.local/bin:$PATH; cd '"$B"' && '"$1"; }

echo "### 1. certbot"
apt-get install -y certbot python3-certbot-nginx >/dev/null

echo "### 2. получить сертификат (nginx-аутентификатор, без правки конфига)"
certbot certonly --nginx -d "$NEW" --non-interactive --agree-tos -m "$EMAIL" \
  --deploy-hook "systemctl reload nginx" --keep-until-expiring

echo "### 3. прописать пути сертификата в конфиг сайта"
FR "bench --site $NEW set-config ssl_certificate /etc/letsencrypt/live/$NEW/fullchain.pem"
FR "bench --site $NEW set-config ssl_certificate_key /etc/letsencrypt/live/$NEW/privkey.pem"

echo "### 4. регенерация nginx с SSL (+редирект 80->443)"
FR "sudo /home/frappe/.local/bin/bench setup nginx --yes"
nginx -t && systemctl reload nginx

echo "### 5. verify"
echo -n "cert files: "; ls /etc/letsencrypt/live/$NEW/ 2>&1 | tr "\n" " "; echo
echo -n "https ping (local): "; curl -s --resolve $NEW:443:127.0.0.1 https://$NEW/api/method/ping; echo
echo -n "http redirect: "; curl -s -o /dev/null -w "%{http_code} -> %{redirect_url}\n" -H "Host: $NEW" http://127.0.0.1/
echo -n "auto-renew timer: "; systemctl is-active certbot.timer 2>/dev/null || echo "check"
echo "### SSL DONE"
