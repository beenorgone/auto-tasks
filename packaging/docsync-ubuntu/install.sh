#!/bin/sh
# Install the archived release for the current Ubuntu user.
set -eu
umask 077

start_services=true
for argument in "$@"; do
    shift
    case "$argument" in
        --no-start) start_services=false ;;
        *) set -- "$@" "$argument" ;;   # folder options go to docsync_setup.py
    esac
done

if [ "$(id -u)" -eq 0 ]; then
    echo 'Chạy bộ cài bằng tài khoản Ubuntu thường.' >&2
    exit 1
fi
if ! /usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo 'Cần Python 3.10 trở lên tại /usr/bin/python3.' >&2
    exit 1
fi

bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case " $* " in
    *' --help '*|*' -h '*)
        echo "Cách dùng: $0 [--no-start] [tùy chọn thư mục]"
        PYTHONPATH="$bundle/app" PYTHONDONTWRITEBYTECODE=1 exec /usr/bin/python3 "$bundle/app/docsync_setup.py" --help ;;
esac
data="$HOME/.local/share/docsync"
app="$data/app"
bin="$HOME/.local/bin"
applications="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
services='ivar-document-sync-app.service ivar-watcher.service'

for artifact in "$app" "$bin/docsync" "$bin/docsync-ubuntu" "$applications/DocSync.desktop" \
    "$units/ivar-document-sync-app.service" "$units/ivar-watcher.service"; do
    if [ -e "$artifact" ] || [ -L "$artifact" ]; then
        printf 'Đã có bản DocSync tại %s. Bộ cài dành cho máy cài mới.\n' "$artifact" >&2
        exit 1
    fi
done
if [ "$start_services" = true ]; then
    systemctl --user show-environment >/dev/null
fi

mkdir -p "$data" "$bin" "$applications" "$units" "$data/state"
stage=$(mktemp -d "$data/install.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp -R -- "$bundle/app/." "$stage/"
mkdir "$stage/vendor"
for wheel in "$bundle"/wheels/*.whl; do
    /usr/bin/python3 -m zipfile -e "$wheel" "$stage/vendor"
done
PYTHONPATH="$stage/vendor" /usr/bin/python3 -c 'import xlrd'
PYTHONPATH="$stage" /usr/bin/python3 "$stage/docsync_setup.py" "$@"

mv -T -- "$stage" "$app"
ln -s "$app/ubuntu-launch" "$bin/docsync"
ln -s "$app/ubuntu-launch" "$bin/docsync-ubuntu"
install -m 644 "$bundle/DocSync.desktop" "$applications/DocSync.desktop"
for unit in $services; do
    install -m 644 "$bundle/systemd/$unit" "$units/$unit"
done

if [ "$start_services" = true ]; then
    systemctl --user daemon-reload
    systemctl --user enable --now $services
fi
printf '\nDocSync %s đã cài tại %s\nMở từ menu ứng dụng hoặc vào http://127.0.0.1:8787/\nĐổi đường dẫn: %s configure\n' \
    "$(cat "$app/VERSION")" "$app" "$bin/docsync-ubuntu"
while read -r tool package purpose; do
    command -v "$tool" >/dev/null 2>&1 || printf 'Chưa có %s (sudo apt install %s): %s\n' "$tool" "$package" "$purpose"
done <<'TOOLS'
pdftotext poppler-utils đọc nội dung PDF
tesseract tesseract-ocr đọc ảnh và PDF scan, thêm tesseract-ocr-vie cho tiếng Việt
php php-cli bóc tách sao kê, thêm php-mbstring php-xml php-zip
rclone rclone đồng bộ và đẩy file lên Google Drive
TOOLS
