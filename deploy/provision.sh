#!/usr/bin/env bash
# =============================================================================
#  Провижининг Frappe CRM + logtex_crm на чистом Ubuntu 24.04 (production).
#  Идемпотентно: безопасно перезапускать. Логи: /var/log/logtex_provision.log
#  Маркер результата: /root/logtex_provision.DONE  (SUCCESS / FAILED stage=...)
# =============================================================================
set -Eeuo pipefail

source /root/logtex_provision.env
export DEBIAN_FRONTEND=noninteractive
APP_SRC="/root/logtex_crm"                     # загруженный исходник нашего app
BENCH_DIR="/home/${FRAPPE_USER}/frappe-bench"
WKHTML_DEB="wkhtmltox_0.12.6.1-3.jammy_amd64.deb"
WKHTML_URL="https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/${WKHTML_DEB}"

CURRENT_STAGE="init"
trap 'rc=$?; echo "[FAIL] stage=${CURRENT_STAGE} rc=${rc} line=${LINENO}"; echo "FAILED stage=${CURRENT_STAGE} rc=${rc}" > /root/logtex_provision.DONE' ERR
stage(){ CURRENT_STAGE="$1"; echo; echo ">>> [$(date +%H:%M:%S)] STAGE: $1"; }

# helper: выполнить команду от пользователя frappe с корректным окружением (nvm + ~/.local/bin)
frappe_run(){
  sudo -u "${FRAPPE_USER}" -H bash -c '
    export NVM_DIR="/home/'"${FRAPPE_USER}"'/.nvm"
    [ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"
    export PATH="/home/'"${FRAPPE_USER}"'/.local/bin:$PATH"
    cd /home/'"${FRAPPE_USER}"'
    '"$1"'
  '
}

# -----------------------------------------------------------------------------
stage "0. swap (на сервере 0 MB — добавим 2G для сборки ассетов)"
if ! swapon --show | grep -q '/swapfile'; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  echo "swap 2G добавлен"
else echo "swap уже есть"; fi

# -----------------------------------------------------------------------------
stage "1. apt: обновление и системные зависимости"
apt-get update -y
apt-get upgrade -y
apt-get install -y \
  git curl wget ca-certificates gnupg software-properties-common build-essential \
  python3-dev python3-pip python3-venv python3-setuptools pipx \
  redis-server \
  mariadb-server mariadb-client default-libmysqlclient-dev \
  xvfb libfontconfig1 libxrender1 fontconfig xfonts-75dpi xfonts-base \
  nginx supervisor cron fail2ban ufw \
  pkg-config libssl-dev libffi-dev libjpeg-dev zlib1g-dev

# -----------------------------------------------------------------------------
stage "2. wkhtmltopdf (patched Qt — нужен для PDF)"
if wkhtmltopdf --version 2>/dev/null | grep -qi 'with patched qt'; then
  echo "patched wkhtmltopdf уже установлен"
else
  cd /tmp && wget -q "$WKHTML_URL" -O "$WKHTML_DEB"
  apt-get install -y "./$WKHTML_DEB"
  wkhtmltopdf --version || true
fi

# -----------------------------------------------------------------------------
stage "3. MariaDB: конфиг utf8mb4 + пароль root (native)"
cat > /etc/mysql/mariadb.conf.d/99-frappe.cnf <<'CNF'
[mysqld]
character-set-client-handshake = FALSE
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci
[mysql]
default-character-set = utf8mb4
CNF
systemctl enable mariadb >/dev/null 2>&1 || true
systemctl restart mariadb
# Установить/подтвердить пароль root. Сначала пробуем через socket (свежая установка),
# иначе — уже задан ранее (повторный прогон) — пропускаем.
if mysql -u root -e "SELECT 1" >/dev/null 2>&1; then
  mysql -u root <<SQL
ALTER USER 'root'@'localhost' IDENTIFIED VIA mysql_native_password USING PASSWORD("${DB_ROOT_PASS}");
FLUSH PRIVILEGES;
SQL
  echo "root пароль MariaDB установлен"
elif mysql -u root -p"${DB_ROOT_PASS}" -e "SELECT 1" >/dev/null 2>&1; then
  echo "root пароль MariaDB уже актуален"
else
  echo "!! Не удалось аутентифицироваться в MariaDB (ни socket, ни пароль)"; exit 1
fi

# -----------------------------------------------------------------------------
stage "4. Пользователь frappe (+ ssh-ключ, + NOPASSWD sudo для setup production)"
if ! id "${FRAPPE_USER}" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "${FRAPPE_USER}"
fi
usermod -aG sudo "${FRAPPE_USER}"
# Ubuntu 24.04 создаёт home с правами 750 → nginx (www-data) не может обойти каталог
# и отдаёт 404 на /assets. Открываем traverse+read для остальных.
chmod o+rx "/home/${FRAPPE_USER}"
echo "${FRAPPE_USER} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/${FRAPPE_USER}
chmod 440 /etc/sudoers.d/${FRAPPE_USER}
install -d -m700 -o "${FRAPPE_USER}" -g "${FRAPPE_USER}" /home/${FRAPPE_USER}/.ssh
if [ -f /root/.ssh/authorized_keys ]; then
  cp /root/.ssh/authorized_keys /home/${FRAPPE_USER}/.ssh/authorized_keys
  chown ${FRAPPE_USER}:${FRAPPE_USER} /home/${FRAPPE_USER}/.ssh/authorized_keys
  chmod 600 /home/${FRAPPE_USER}/.ssh/authorized_keys
fi

# -----------------------------------------------------------------------------
stage "5. Node 20 + yarn (через nvm, от пользователя frappe)"
if ! frappe_run 'command -v node >/dev/null 2>&1 && node -v | grep -q "^v20"'; then
  frappe_run 'curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash'
  frappe_run 'export NVM_DIR="$HOME/.nvm"; . "$NVM_DIR/nvm.sh"; nvm install 20 && nvm alias default 20 && npm install -g yarn'
fi
frappe_run 'node -v; yarn -v || npm i -g yarn'

# -----------------------------------------------------------------------------
stage "6. frappe-bench + uv через pipx"
if ! frappe_run 'command -v bench >/dev/null 2>&1'; then
  frappe_run 'pipx install frappe-bench && pipx ensurepath'
fi
# Свежий bench использует uv для создания venv — ставим его на PATH пользователя frappe.
if ! frappe_run 'command -v uv >/dev/null 2>&1'; then
  frappe_run 'pipx install uv'
fi
frappe_run 'bench --version; uv --version'

# -----------------------------------------------------------------------------
stage "7. bench init (Frappe ${FRAPPE_BRANCH})"
if [ ! -d "${BENCH_DIR}" ]; then
  frappe_run "bench init --frappe-branch ${FRAPPE_BRANCH} --verbose frappe-bench"
else echo "frappe-bench уже существует"; fi
frappe_run "cd frappe-bench && bench config dns_multitenant off || true"

# -----------------------------------------------------------------------------
stage "8. Приложения: crm + logtex_crm (get-app)"
# Frappe CRM
if [ ! -d "${BENCH_DIR}/apps/crm" ]; then
  frappe_run "cd frappe-bench && bench get-app --branch ${CRM_BRANCH} crm"
else echo "app crm уже получен"; fi
# Наш app: копируем исходник, делаем git-репо, get-app
if [ ! -d "${BENCH_DIR}/apps/logtex_crm" ]; then
  rm -rf /home/${FRAPPE_USER}/logtex_crm_src
  cp -r "${APP_SRC}" /home/${FRAPPE_USER}/logtex_crm_src
  chown -R ${FRAPPE_USER}:${FRAPPE_USER} /home/${FRAPPE_USER}/logtex_crm_src
  frappe_run 'cd logtex_crm_src && git init -q && git add -A && git -c user.email=deploy@logtex -c user.name=deploy commit -qm "logtex_crm initial" || true'
  frappe_run "cd frappe-bench && bench get-app /home/${FRAPPE_USER}/logtex_crm_src"
else echo "app logtex_crm уже получен"; fi

# -----------------------------------------------------------------------------
stage "9. Создание сайта ${SITE_NAME}"
if [ ! -d "${BENCH_DIR}/sites/${SITE_NAME}" ]; then
  frappe_run "cd frappe-bench && bench new-site '${SITE_NAME}' \
      --db-root-username root --db-root-password '${DB_ROOT_PASS}' \
      --admin-password '${ADMIN_PASS}' --no-mariadb-socket"
else echo "сайт уже существует"; fi
frappe_run "cd frappe-bench && bench use '${SITE_NAME}' && bench config dns_multitenant off || true"

# -----------------------------------------------------------------------------
stage "10. Production: nginx + supervisor (СТАРТУЕТ redis/воркеры — нужны для install/migrate)"
rm -f /etc/nginx/sites-enabled/default
frappe_run "cd frappe-bench && sudo /home/${FRAPPE_USER}/.local/bin/bench setup production ${FRAPPE_USER} --yes"
# Фикс A: bench из pipx не определяет свой путь → в supervisor.conf команды воркеров = "None".
sed -i "s#^command=None #command=/home/${FRAPPE_USER}/.local/bin/bench #" "${BENCH_DIR}/config/supervisor.conf"
# Фикс B: сгенерированный nginx.conf ссылается на log_format main, которого нет по умолчанию.
cat > /etc/nginx/conf.d/00-logformat.conf <<'NG'
log_format main '$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"';
NG
# bench иногда НЕ кладёт симлинки в conf.d — гарантируем вручную (иначе supervisor пуст → redis не стартует)
ln -sf "${BENCH_DIR}/config/supervisor.conf" /etc/supervisor/conf.d/frappe-bench.conf
[ -e /etc/nginx/conf.d/frappe-bench.conf ] || ln -sf "${BENCH_DIR}/config/nginx.conf" /etc/nginx/conf.d/frappe-bench.conf
sleep 3
sudo supervisorctl reread || true
sudo supervisorctl update || true
sudo supervisorctl start all || true
# ждём, пока redis_cache реально поднимется на 13000
for i in $(seq 1 20); do ss -tlnH 2>/dev/null | grep -q ":13000" && break; sleep 2; done
echo "--- supervisor status ---"; sudo supervisorctl status 2>/dev/null | awk '{print $1" "$2}' || true
echo "--- redis ports ---"; ss -tlnH 2>/dev/null | awk '{print $4}' | grep -oE ':(11000|13000)$' | sort -u | tr '\n' ' '; echo

# -----------------------------------------------------------------------------
stage "11. Приложения на сайт + миграции + сборка"
frappe_run "cd frappe-bench && bench --site '${SITE_NAME}' install-app crm" || echo "crm уже установлен — пропускаю"
frappe_run "cd frappe-bench && bench --site '${SITE_NAME}' install-app logtex_crm" || echo "logtex_crm install-app: см. лог выше"
frappe_run "cd frappe-bench && bench --site '${SITE_NAME}' migrate"
frappe_run "cd frappe-bench && bench build"
frappe_run "cd frappe-bench && bench --site '${SITE_NAME}' scheduler enable || true"
frappe_run "cd frappe-bench && bench --site '${SITE_NAME}' set-config host_name 'http://${SITE_NAME}' || true"
frappe_run "cd frappe-bench && sudo /home/${FRAPPE_USER}/.local/bin/bench setup nginx --yes || true"
sudo supervisorctl restart all >/dev/null 2>&1 || true
systemctl reload nginx || systemctl restart nginx || true
# Проверка: logtex_crm обязан быть установлен на сайте
if ! frappe_run "cd frappe-bench && bench --site '${SITE_NAME}' list-apps" | grep -qE '^logtex_crm'; then
  echo "!! logtex_crm НЕ установлен на сайте — см. лог"; exit 1
fi
echo "OK: logtex_crm установлен на сайте"

# -----------------------------------------------------------------------------
stage "12. Firewall (ufw): 22, 80, 443"
ufw allow OpenSSH || ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
systemctl enable fail2ban >/dev/null 2>&1 || true
systemctl restart fail2ban || true

# -----------------------------------------------------------------------------
stage "13. Итоговые версии"
echo "Frappe apps:"; frappe_run "cd frappe-bench && bench version" || true
echo "SUCCESS" > /root/logtex_provision.DONE
echo ">>> ГОТОВО. SUCCESS."
