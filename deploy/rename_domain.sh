#!/usr/bin/env bash
set -euo pipefail
OLD=v2202607375882477561.goodsrv.de
NEW=onboard.nexosz.com
B=/home/frappe/frappe-bench
FR(){ sudo -u frappe -H bash -c 'export PATH=/home/frappe/.local/bin:$PATH; cd '"$B"' && '"$1"; }

echo "### 1. backup сайта"
FR "bench --site $OLD backup" | tail -2

echo "### 2. dns_multitenant on (nginx будет роутить по хосту)"
FR "bench config dns_multitenant on"

echo "### 3. stop services"
supervisorctl stop all >/dev/null 2>&1 || true; sleep 2

echo "### 4. переименование папки сайта $OLD -> $NEW"
mv "$B/sites/$OLD" "$B/sites/$NEW"

echo "### 5. currentsite + host_name"
FR "bench use $NEW"
FR "bench --site $NEW set-config host_name https://$NEW"

echo "### 6. start services"
supervisorctl start all >/dev/null 2>&1 || true; sleep 6

echo "### 7. регенерация nginx под новый домен"
FR "sudo /home/frappe/.local/bin/bench setup nginx --yes"
[ -e /etc/nginx/conf.d/00-logformat.conf ] || cat > /etc/nginx/conf.d/00-logformat.conf <<'NG'
log_format main '$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"';
NG
nginx -t && systemctl reload nginx

echo "### 8. verify"
echo -n "server_name в конфиге: "; grep -m1 "server_name" "$B/config/nginx.conf" | tr -s " "
echo -n "currentsite: "; cat "$B/sites/currentsite.txt"; echo
echo -n "http via $NEW /api/method/ping: "; curl -s -H "Host: $NEW" http://127.0.0.1/api/method/ping; echo
echo "### RENAME DONE"
