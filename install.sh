#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_ENV_FILE="$APP_DIR/.env"
SERVICE_USER="mcpserver"
ENV_FILE="/etc/mcp-server.env"
SERVICE_FILE="/etc/systemd/system/mcp-server.service"

if [[ -f "$LOCAL_ENV_FILE" ]]; then
	while IFS='=' read -r key value || [[ -n "$key" ]]; do
		key="${key//$'\r'/}"
		[[ -z "$key" || "$key" =~ ^[[:space:]]*# ]] && continue
		key="${key//[[:space:]]/}"
		value="${value//$'\r'/}"
		value="${value#\"}"
		value="${value%\"}"
		value="${value#\'}"
		value="${value%\'}"
		case "$key" in
			MCP_HOST|MCP_PORT|MCP_LOG_LEVEL|MCP_ALLOWED_ROOTS)
				if [[ -z "${!key:-}" && -n "$value" ]]; then
					printf -v "$key" '%s' "$value"
				fi
				;;
		esac
	done < "$LOCAL_ENV_FILE"
fi

MCP_HOST="${MCP_HOST:-0.0.0.0}"
MCP_PORT="${MCP_PORT:-8000}"
MCP_LOG_LEVEL="${MCP_LOG_LEVEL:-INFO}"
ALLOWED_ROOTS="${MCP_ALLOWED_ROOTS:-$APP_DIR}"

if [[ "${EUID}" -ne 0 ]]; then
	echo "Ejecuta este script como root: sudo ./install.sh" >&2
	exit 1
fi

IFS=':' read -r -a RAW_ROOTS <<< "$ALLOWED_ROOTS"
ROOT_LIST=()
for dir in "$APP_DIR" "${RAW_ROOTS[@]}"; do
	[[ -z "$dir" ]] && continue
	if [[ ! -d "$dir" ]]; then
		echo "No existe el directorio autorizado: $dir" >&2
		echo "Créalo o corrige MCP_ALLOWED_ROOTS antes de continuar." >&2
		exit 1
	fi
	real_dir="$(readlink -f "$dir")"
	case "$real_dir" in
		/|/bin|/boot|/dev|/etc|/lib|/lib64|/proc|/root|/run|/sbin|/sys|/usr|/var|/bin/*|/boot/*|/dev/*|/etc/*|/lib/*|/lib64/*|/proc/*|/run/*|/sbin/*|/sys/*|/usr/*|/var/*)
			echo "Ruta no permitida para ACLs del sistema: $dir (resuelta a $real_dir)." >&2
			echo "Corrige MCP_ALLOWED_ROOTS: usa solo directorios de trabajo concretos." >&2
			exit 1
			;;
	esac
	seen=false
	for existing in "${ROOT_LIST[@]:-}"; do
		if [[ "$existing" == "$dir" ]]; then
			seen=true
			break
		fi
	done
	if [[ "$seen" == false ]]; then
		ROOT_LIST+=("$dir")
	fi
done

READ_WRITE_PATHS="${ROOT_LIST[*]}"
PROTECT_HOME="true"
for dir in "${ROOT_LIST[@]}"; do
	if [[ "$dir" == /home || "$dir" == /home/* ]]; then
		PROTECT_HOME="false"
		break
	fi
done

REQUIRED_PACKAGES=(python3-venv python3-pip acl openssl)
MISSING_PACKAGES=()
for pkg in "${REQUIRED_PACKAGES[@]}"; do
	dpkg -s "$pkg" >/dev/null 2>&1 || MISSING_PACKAGES+=("$pkg")
done
if [[ ${#MISSING_PACKAGES[@]} -gt 0 ]]; then
	apt-get update
	DEBIAN_FRONTEND=noninteractive apt-get install -y "${MISSING_PACKAGES[@]}"
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
	useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi

DOCKER_GROUP_LINE="# docker group not present at install time"
if getent group docker >/dev/null 2>&1; then
	usermod -aG docker "$SERVICE_USER"
	DOCKER_GROUP_LINE="SupplementaryGroups=docker"
else
	echo "AVISO: el grupo 'docker' no existe. Las herramientas Docker requieren instalar Docker y ejecutar de nuevo este script." >&2
fi

install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$APP_DIR/data" "$APP_DIR/logs"

# Give the service account read/write access only to the explicitly approved trees.
for dir in "${ROOT_LIST[@]}"; do
	setfacl -R -m "u:${SERVICE_USER}:rwX" "$dir"
	find "$dir" -type d -exec setfacl -m "d:u:${SERVICE_USER}:rwx" {} +
done

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [[ ! -f "$ENV_FILE" ]]; then
	TOKEN="$(openssl rand -hex 32)"
	cat > "$ENV_FILE" <<EOF
MCP_HOST=${MCP_HOST}
MCP_PORT=${MCP_PORT}
MCP_BEARER_TOKEN=${TOKEN}
MCP_DB_PATH=${APP_DIR}/data/memory.db
MCP_ALLOWED_ROOTS=${ALLOWED_ROOTS}
MCP_LOG_LEVEL=${MCP_LOG_LEVEL}
EOF
	chmod 600 "$ENV_FILE"
	echo "Se ha generado un token nuevo en $ENV_FILE"
else
	echo "Se conserva la configuración existente: $ENV_FILE"
fi

sed \
	-e "s|__APP_DIR__|${APP_DIR}|g" \
	-e "s|__PROTECT_HOME__|${PROTECT_HOME}|g" \
	-e "s|__READ_WRITE_PATHS__|${READ_WRITE_PATHS}|g" \
	-e "s|__DOCKER_GROUP_LINE__|${DOCKER_GROUP_LINE}|g" \
	"$APP_DIR/mcp-server.service" > "$SERVICE_FILE"
chmod 0644 "$SERVICE_FILE"

chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/data" "$APP_DIR/logs"
systemctl daemon-reload
systemctl enable mcp-server
# restart (not --now): supplementary group changes only apply to a freshly started process.
systemctl restart mcp-server

EFFECTIVE_PORT="$(grep '^MCP_PORT=' "$ENV_FILE" | cut -d= -f2- | tr -d '\r')"
EFFECTIVE_PORT="${EFFECTIVE_PORT:-$MCP_PORT}"

echo
echo "MCP Server instalado en: $APP_DIR"
echo "Raíces autorizadas:      $ALLOWED_ROOTS"
echo "Endpoint: http://<IP_DEL_SERVIDOR>:${EFFECTIVE_PORT}/mcp"
echo "Health:   http://<IP_DEL_SERVIDOR>:${EFFECTIVE_PORT}/healthz"
echo "Token (guárdalo; no lo publiques):"
grep '^MCP_BEARER_TOKEN=' "$ENV_FILE" | cut -d= -f2-
echo
echo "Estado: systemctl status mcp-server --no-pager"
