#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/mcp-server"
SERVICE_USER="mcpserver"
ENV_FILE="/etc/mcp-server.env"

if [[ "${EUID}" -ne 0 ]]; then
	echo "Ejecuta este script como root: sudo ./install.sh" >&2
	exit 1
fi

for dir in /opt/ellazobot /opt/proyectos "$APP_DIR"; do
	if [[ ! -d "$dir" ]]; then
		echo "No existe el directorio autorizado: $dir" >&2
		echo "Créalo o corrige la configuración antes de continuar." >&2
		exit 1
	fi
done

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip acl openssl

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
	useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi

install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$APP_DIR/data" "$APP_DIR/logs"

# Give the service account read/write access only to the explicitly approved trees.
for dir in /opt/ellazobot /opt/proyectos "$APP_DIR"; do
	setfacl -R -m "u:${SERVICE_USER}:rwX" "$dir"
	find "$dir" -type d -exec setfacl -m "d:u:${SERVICE_USER}:rwx" {} +
done

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [[ ! -f "$ENV_FILE" ]]; then
	TOKEN="$(openssl rand -hex 32)"
	cat > "$ENV_FILE" <<EOF
MCP_HOST=0.0.0.0
MCP_PORT=8000
MCP_BEARER_TOKEN=${TOKEN}
MCP_DB_PATH=/opt/mcp-server/data/memory.db
MCP_ALLOWED_ROOTS=/opt/ellazobot:/opt/mcp-server:/opt/proyectos
MCP_LOG_LEVEL=INFO
EOF
	chmod 600 "$ENV_FILE"
	echo "Se ha generado un token nuevo en $ENV_FILE"
else
	echo "Se conserva la configuración existente: $ENV_FILE"
fi

install -m 0644 "$APP_DIR/mcp-server.service" /etc/systemd/system/mcp-server.service
chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/data" "$APP_DIR/logs"
systemctl daemon-reload
systemctl enable --now mcp-server

echo
echo "MCP Server instalado."
echo "Endpoint: http://<IP_DEL_SERVIDOR>:8000/mcp"
echo "Health:   http://<IP_DEL_SERVIDOR>:8000/healthz"
echo "Token (guárdalo; no lo publiques):"
grep '^MCP_BEARER_TOKEN=' "$ENV_FILE" | cut -d= -f2-
echo
echo "Estado: systemctl status mcp-server --no-pager"
