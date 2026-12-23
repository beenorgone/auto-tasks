#!/usr/bin/env bash
# Preview by default; run --clean in an interactive terminal to remove caches.
set -euo pipefail
mode=${1:---preview}
case "$mode" in --preview|--clean) ;; *) echo "Usage: $0 [--preview|--clean]" >&2; exit 2;; esac

report() {
  echo '=== Root filesystem ==='
  df -h /
  echo '=== Snap download cache (requires sudo to measure fully) ==='
  if [[ "$mode" == --clean ]]; then
    sudo du -sh /var/lib/snapd/cache
  else
    du -sh /var/lib/snapd/cache 2>/dev/null || echo 'Run sudo du -sh /var/lib/snapd/cache for the full size.'
  fi
  echo '=== Docker usage ==='
  if command -v docker >/dev/null; then
    if [[ "$mode" == --clean ]]; then sudo docker system df;
    else docker system df || echo 'Docker unavailable or requires sudo.'; fi
  fi
}

if [[ "$mode" == --clean ]]; then sudo -v; fi
report
if [[ "$mode" == --preview ]]; then
  echo 'Preview only. Run with --clean to clear Snap download cache and Docker build cache.'
  exit 0
fi
echo 'Removes Snap download cache and all unused Docker build cache.'
echo 'Keeps installed apps, Docker containers, images, volumes and project files.'
read -r -p 'Type CLEAN to continue: ' answer
[[ "$answer" == CLEAN ]] || { echo 'Cancelled.'; exit 0; }
sudo find /var/lib/snapd/cache -maxdepth 1 -type f -delete
if command -v docker >/dev/null; then sudo docker builder prune --all --force; fi
report
