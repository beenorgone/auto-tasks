# System cache cleanup

Preview without changing anything:

```bash
bash scripts/system-cache-cleanup.sh
```

Clean interactively (asks for sudo and the word `CLEAN`):

```bash
bash scripts/system-cache-cleanup.sh --clean
```

Removes only Snap download cache files and unused Docker build cache. Future
downloads and builds may take longer. Does not prune images, containers or
volumes, remove installed Snap revisions, or touch project data. Stop active
Snap installations/updates before running. A failed command stops the script;
earlier cleanup may already have completed. Preview without sudo can undercount
protected Snap cache files.
