#!/bin/sh
# Package the runnable DocSync source and its pinned XLS dependency.
set -eu

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 /path/DocSync-Ubuntu.tar.gz" >&2
    exit 2
fi

source_dir=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
packaging="$source_dir/packaging/docsync-ubuntu"
archive=$(realpath -m -- "$1")
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
bundle="$stage/DocSync-Ubuntu"
mkdir -p "$bundle/app" "$bundle/systemd" "$bundle/wheels"

# Patterns, not a hand-kept list: a new module or page must not be left out of the release.
for file in "$source_dir"/docsync*.py "$source_dir"/docsync*.html "$source_dir"/docsync*.js "$source_dir"/docsync*.css \
    "$source_dir"/automation-center.html "$source_dir"/automation-center.js "$source_dir"/automation-center.css \
    "$source_dir"/automation_center.py "$source_dir"/docsync "$source_dir"/doc-sync-app.py "$source_dir"/unc_db.py \
    "$source_dir"/wip-organizer.py "$source_dir"/ivar-documents-organizer.sh "$source_dir"/erp-drive-zones.txt; do
    cp -- "$file" "$bundle/app/"
done
cp -R -- "$source_dir/statement-parser" "$bundle/app/"
revision=$(git -C "$source_dir" rev-parse --short HEAD 2>/dev/null || echo unknown)
[ -z "$(git -C "$source_dir" status --porcelain -uno 2>/dev/null)" ] || revision="$revision+local"
printf '%s-%s\n' "$(date +%Y%m%d)" "$revision" > "$bundle/app/VERSION"

mkdir -p "$bundle/app/chrome-extension"
cp -R -- "$source_dir/chrome-extension/docsync-sources" "$bundle/app/chrome-extension/"

install -m 755 "$packaging/ubuntu-launch" "$bundle/app/ubuntu-launch"
install -m 644 "$source_dir/packaging/docsync-desktop/warehouse_setup.py" "$bundle/app/warehouse_setup.py"
install -m 644 "$packaging/docsync_setup.py" "$bundle/app/docsync_setup.py"
install -m 755 "$packaging/install.sh" "$bundle/install.sh"
install -m 644 "$packaging/README.md" "$packaging/DocSync.desktop" "$bundle/"

for spec in ivar-document-sync-app:app ivar-watcher:watcher; do
    unit="${spec%:*}.service"
    entry="${spec#*:}"
    sed -e '/^\[Service\]$/a Environment=TZ=Asia/Ho_Chi_Minh' \
        -e 's|^WorkingDirectory=.*|WorkingDirectory=%h/.local/share/docsync/app|' \
        -e "s|^ExecStart=.*|ExecStart=%h/.local/share/docsync/app/ubuntu-launch $entry|" \
        "$source_dir/systemd/$unit" > "$bundle/systemd/$unit"
done

python3 -m pip download --disable-pip-version-check --no-deps --only-binary=:all: \
    -r "$source_dir/requirements-docsync.txt" --dest "$bundle/wheels"

# Both services must import from the bundle alone, in an empty home, or nothing is released.
mkdir "$stage/home" "$stage/vendor"
for wheel in "$bundle"/wheels/*.whl; do python3 -m zipfile -e "$wheel" "$stage/vendor"; done
(
    cd "$stage/home"
    env -i PATH="$PATH" HOME="$stage/home" LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$bundle/app:$stage/vendor" sh -c '
        python3 "$1/doc-sync-app.py" --help && python3 -c "import docsync_watcher, docsync, docsync_setup"' sh "$bundle/app"
) >/dev/null || { echo 'Bản đóng gói thiếu file hoặc không khởi động được.' >&2; exit 1; }
mkdir -p "$(dirname -- "$archive")"
tar -czf "$stage/bundle.tar.gz" -C "$stage" DocSync-Ubuntu
install -m 644 "$stage/bundle.tar.gz" "$archive"
printf '%s\n' "$archive"
