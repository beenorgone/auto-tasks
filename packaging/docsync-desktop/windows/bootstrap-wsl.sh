#!/bin/sh
# Runs as root only inside the dedicated DocSync-Warehouse instance.
set -eu
umask 077
claim=false
if [ "$1" = --claim ]; then
    claim=true
    installation_id=$2
else
    bundle=$1
    windows_downloads=$2
    installation_id=$3
fi
case "$installation_id" in *[!a-f0-9]*|'') echo 'Invalid installation identity' >&2; exit 1;; esac
marker=/etc/docsync-warehouse-owned
if [ -e "$marker" ] && [ "$(cat "$marker")" != "$installation_id" ]; then
    echo 'This WSL instance belongs to another installation.' >&2; exit 1
fi
printf '%s' "$installation_id" > "$marker"
[ "$claim" = false ] || exit 0
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get upgrade -y --with-new-pkgs
apt-get install -y --no-install-recommends python3 ca-certificates tzdata systemd-sysv dbus-user-session \
    poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-vie util-linux
if ! id docsync >/dev/null 2>&1; then useradd --create-home --shell /bin/bash docsync; fi
user_home=$(getent passwd docsync | cut -d: -f6)
install -d -o docsync -g docsync -m 700 /var/lib/docsync-warehouse
stage=$(mktemp -d /var/lib/docsync-warehouse/setup.XXXXXX)
trap 'rm -rf -- "$stage"' EXIT
tar -xzf "$bundle" -C "$stage"
chown -R docsync:docsync "$stage"
app="$user_home/.local/share/docsync/app"
if [ ! -f "$app/.warehouse-install" ]; then
    if [ -e "$app" ]; then echo 'Existing unmanaged DocSync installation; stop without overwriting.' >&2; exit 1; fi
    runuser -u docsync -- env HOME="$user_home" "$stage/DocSync-Ubuntu/install.sh" --no-start --yes
fi
runuser -u docsync -- env HOME="$user_home" PYTHONPATH="$app" /usr/bin/python3 "$app/warehouse_setup.py" --downloads "$windows_downloads"
printf '%s\n' warehouse-v0.2 > "$app/.warehouse-install"
chown docsync:docsync "$app/.warehouse-install"
for unit in ivar-document-sync-app ivar-watcher; do
    directory="$user_home/.config/systemd/user/$unit.service.d"
    install -d -o docsync -g docsync "$directory"
    printf '[Service]\nEnvironment=DOCSYNC_INSTANCE_ID=%s\n' "$installation_id" > "$directory/warehouse.conf"
    chown docsync:docsync "$directory/warehouse.conf"
done
cat > /etc/wsl.conf <<'EOF'
[boot]
systemd=true
[user]
default=docsync
EOF
install -d /usr/local/lib/docsync-warehouse
cat > /usr/local/lib/docsync-warehouse/start.sh <<'EOF'
#!/bin/sh
set -eu
[ "$(cat /proc/1/comm)" = systemd ] || { echo 'WSL systemd is not active. Restart the dedicated instance.' >&2; exit 1; }
uid=$(id -u docsync)
loginctl enable-linger docsync
systemctl start "user@$uid.service"
runuser -u docsync -- env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
    /bin/sh -c 'systemctl --user daemon-reload && systemctl --user enable --now ivar-document-sync-app.service ivar-watcher.service'
# Keep an active Windows WSL handle; systemd services alone do not keep WSL alive.
exec runuser -u docsync -- /bin/sleep infinity
EOF
chmod 755 /usr/local/lib/docsync-warehouse/start.sh
printf '%s\n' 'WSL configuration complete. Restart this instance to activate systemd.'
