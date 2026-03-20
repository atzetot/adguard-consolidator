# 🛡️ AdGuard Consolidator

Pulls all your AdGuard Home filter lists, deduplicates them, runs AI-powered
analysis on target websites to propose new rules, then publishes everything to
your GitHub repo and subscribes AdGuard Home to the result.

---

## Setup

### 1. Install dependencies (on the host where AdGuard runs)
```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

### 2. Configure `config.yaml`
Fill in your values:
- `adguard.host` — use `http://127.0.0.1:auto` to auto-discover a dynamic admin port (e.g. Home Assistant OS), or set a fixed URL like `http://192.168.1.50:3000`
- `adguard.username` / `adguard.password`
- `github.token` — [create a PAT](https://github.com/settings/tokens) with `repo` scope
- `github.owner` / `github.repo` — your repo details (must be **public** so AdGuard can fetch it)
- `github.file_path` — where in your repo to store the list (e.g. `filters/consolidated.txt`)

### 3. Create the output folder in your GitHub repo
Make sure the folder exists (e.g. `filters/`) — commit an empty `.gitkeep` if needed.

---

## Usage

```bash
# Full run: consolidate + push to GitHub + register with AdGuard Home
venv/bin/python3 run.py --no-analyze

# Test run — does everything but doesn't push anywhere
venv/bin/python3 run.py --dry-run

# Include AI-powered analysis (requires ANTHROPIC_API_KEY env var)
venv/bin/python3 run.py
```

---

## AdGuard Home on Home Assistant OS (HAOS)

HAOS runs AdGuard Home as an add-on with `host_network: true`. The admin UI port is
**dynamically assigned at startup** — it is not accessible from the LAN, only from the host itself.

Set `adguard.host: "http://127.0.0.1:auto"` in `config.yaml`. The pipeline will discover
the correct port at runtime by scanning local listeners and testing each one.

This means the script must run **on the HAOS host** (via SSH), not from a remote machine.

---

## File Structure

```
adguard-consolidator/
├── config.yaml          # Your configuration (keep private, never commit)
├── run.py               # Master orchestration script
├── fetch_lists.py       # Pull lists from AdGuard Home API
├── consolidate.py       # Deduplicate + normalize rules
├── analyze_site.py      # AI-powered site analysis → new rules
├── push_to_github.py    # Commit list to GitHub
├── push_to_adguard.py   # Register list with AdGuard Home
├── requirements.txt
└── output/
    └── consolidated.txt # Local copy of the final list
```

---

## Notes

- `config.yaml` contains credentials — never commit it
- The filter repo on GitHub must be **public** — AdGuard fetches the raw URL directly
- AdGuard Home auto-refreshes subscribed lists on its own schedule (default: 3 days)
- The `add_url` API call may take 30–60 seconds on first run (AdGuard downloads the full list to validate it)
- Run via cron on the host to keep your list fresh automatically

---

## Built with assistance from Claude Code

This pipeline was developed and deployed with [Claude Code](https://claude.ai/claude-code) (Anthropic).

Claude helped with:
- Analysing the existing codebase and understanding the intended pipeline
- Adapting the AdGuard API integration to work with Home Assistant OS, where the admin port is
  dynamically assigned at startup and only accessible from the host itself
- Discovering the dynamic port at runtime via `netstat` scan (`fetch_lists.py`)
- Deploying the pipeline to the HAOS host over SSH (including file transfer without SFTP,
  Python venv setup under PEP 668 managed Python, and base64-encoded file staging)
- Debugging the GitHub private repo 404 (AdGuard needs a public raw URL to subscribe)
- End-to-end testing: 31 filter lists → 2,093,203 lines → 1,600,781 unique rules, published and subscribed
