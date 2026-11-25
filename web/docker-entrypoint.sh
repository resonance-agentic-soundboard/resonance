#!/bin/sh
set -eu

CERT_DIR="/etc/nginx/certs"
CERT_FILE="${CERT_DIR}/resonance.crt"
KEY_FILE="${CERT_DIR}/resonance.key"
META_FILE="${CERT_DIR}/.tls_hosts"
CONF_FILE="/tmp/resonance-openssl.cnf"

mkdir -p "$CERT_DIR"

RAW_TLS_HOSTS="${TLS_HOSTS:-}"
NORM_TLS_HOSTS="$(printf '%s' "$RAW_TLS_HOSTS" | tr ',;\t\r\n' '     ' | xargs 2>/dev/null || true)"

# If user placed custom resonance.crt + resonance.key without .tls_hosts marker, preserve them.
if [ -f "$CERT_FILE" ] && [ -f "$KEY_FILE" ] && [ ! -f "$META_FILE" ]; then
  chmod 600 "$KEY_FILE" 2>/dev/null || true
  echo "[resonance-web] Using user-provided TLS certificate in ${CERT_DIR}"
  exec "$@"
fi

NEED_GEN=0
if [ ! -f "$CERT_FILE" ] || [ ! -f "$KEY_FILE" ]; then
  NEED_GEN=1
elif [ -f "$META_FILE" ]; then
  PREV_HOSTS="$(cat "$META_FILE" 2>/dev/null || true)"
  if [ "$PREV_HOSTS" != "$NORM_TLS_HOSTS" ]; then
    NEED_GEN=1
  fi
fi

if [ "$NEED_GEN" -eq 1 ]; then
  DAYS="${TLS_CERT_DAYS:-825}"
  case "$DAYS" in
    ''|*[!0-9]*)
      DAYS="825"
      ;;
  esac
  if [ "$DAYS" -lt 1 ] 2>/dev/null; then
    DAYS="825"
  fi

  cat > "$CONF_FILE" <<'EOF'
[req]
default_bits = 2048
prompt = no
default_md = sha256
x509_extensions = v3_req
distinguished_name = dn

[dn]
CN = Resonance Local Gateway

[v3_req]
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[alt_names]
EOF

  DNS_IDX=1
  IP_IDX=1
  SEEN_ENTRIES=" "

  add_dns() {
    val="$1"
    case "$SEEN_ENTRIES" in
      *" dns:${val} "*) return 0 ;;
    esac
    SEEN_ENTRIES="${SEEN_ENTRIES}dns:${val} "
    printf 'DNS.%d = %s\n' "$DNS_IDX" "$val" >> "$CONF_FILE"
    DNS_IDX=$((DNS_IDX + 1))
  }

  add_ip() {
    val="$1"
    case "$SEEN_ENTRIES" in
      *" ip:${val} "*) return 0 ;;
    esac
    SEEN_ENTRIES="${SEEN_ENTRIES}ip:${val} "
    printf 'IP.%d = %s\n' "$IP_IDX" "$val" >> "$CONF_FILE"
    IP_IDX=$((IP_IDX + 1))
  }

  is_valid_ipv4() {
    printf '%s' "$1" | grep -Eq '^([0-9]{1,3}\.){3}[0-9]{1,3}$'
  }

  is_valid_ipv6() {
    case "$1" in
      *:*)
        printf '%s' "$1" | grep -Eq '^[0-9A-Fa-f:]+$'
        return $?
        ;;
      *)
        return 1
        ;;
    esac
  }

  is_valid_dns() {
    printf '%s' "$1" | grep -Eq '^[A-Za-z0-9*]([A-Za-z0-9.*-]*[A-Za-z0-9])?$'
  }

  add_dns "localhost"
  add_ip "127.0.0.1"
  add_ip "::1"

  # Auto-include container hostname and non-loopback IPs if valid
  HOST_NAME="$(hostname 2>/dev/null || true)"
  if [ -n "$HOST_NAME" ] && is_valid_dns "$HOST_NAME"; then
    add_dns "$HOST_NAME"
  fi
  for ip_candidate in $(hostname -i 2>/dev/null || true); do
    if is_valid_ipv4 "$ip_candidate"; then
      add_ip "$ip_candidate"
    elif is_valid_ipv6 "$ip_candidate"; then
      add_ip "$ip_candidate"
    fi
  done

  # Include user-specified LAN IPs / hostnames from TLS_HOSTS
  for entry in $NORM_TLS_HOSTS; do
    if is_valid_ipv4 "$entry" || is_valid_ipv6 "$entry"; then
      add_ip "$entry"
    elif is_valid_dns "$entry"; then
      add_dns "$entry"
    else
      echo "[resonance-web] Ignoring invalid TLS_HOSTS entry: ${entry}" >&2
    fi
  done

  echo "[resonance-web] Generating self-signed TLS certificate (${DAYS}d) in ${CERT_DIR}..."
  openssl req -x509 -nodes -newkey rsa:2048 -days "$DAYS" \
    -keyout "$KEY_FILE" -out "$CERT_FILE" -config "$CONF_FILE" >/dev/null 2>&1
  rm -f "$CONF_FILE"
  chmod 600 "$KEY_FILE"
  chmod 644 "$CERT_FILE"
  printf '%s' "$NORM_TLS_HOSTS" > "$META_FILE"
  echo "[resonance-web] TLS certificate ready."
else
  chmod 600 "$KEY_FILE" 2>/dev/null || true
fi

exec "$@"
