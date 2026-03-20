# AdGuard Consolidator

A pipeline that pulls all your AdGuard Home filter lists, intelligently deduplicates and compresses them, appends curated modern ad-tech rules, publishes the result to a GitHub repository, and keeps AdGuard Home subscribed to it — so you maintain a single, optimised master list instead of 30+ overlapping ones.

---

## Why

AdGuard Home lets you subscribe to many filter lists. The problem: lists overlap heavily. When you have 30 lists, the same domain appears across dozens of them, and subdomains are often blocked individually even when the parent domain is already blocked. The result is a bloated ruleset that costs AdGuard memory and CPU for zero extra coverage.

This pipeline solves that by:

1. **Fetching** all subscribed lists (even disabled ones) directly from the source
2. **Consolidating** — exact dedup, subdomain subsumption, hosts/network overlap removal
3. **Augmenting** — adding curated rules for modern ad technology not covered by standard lists
4. **Publishing** a single master list to GitHub
5. **Subscribing** AdGuard Home to it, then disabling the original source lists

The result is a smaller, faster, more comprehensive ruleset with no duplicate work.

---

## Results (real run, 31 source lists)

| Stage | Rules |
|-------|-------|
| Raw downloaded lines | 2,093,203 |
| After exact deduplication | 1,600,781 |
| After subdomain subsumption | −65,750 |
| After hosts/network overlap removal | −100,864 |
| **Final master list** | **1,434,639** |
| Curated modern ad-tech rules added | +181 |

**10% smaller than naive dedup, with broader coverage.**

---

## How It Works

```
fetch_lists.py       Pull all source list URLs from AdGuard Home API
                     (fetches both enabled and disabled lists;
                      skips the consolidated list itself to avoid loops)
        ↓
consolidate.py       1. Normalize + strip blanks/comments
                     2. Exact deduplication (case-insensitive)
                     3. Subdomain subsumption:
                        remove ||sub.example.com^ when ||example.com^ exists
                     4. Hosts dedup:
                        remove 0.0.0.0 example.com when ||example.com^ already blocks it
        ↓
claude_rules.txt     Append curated rules (see below)
        ↓
push_to_github.py    Commit consolidated list to your GitHub repo via API
        ↓
push_to_adguard.py   Register the raw GitHub URL with AdGuard Home
                     (first run: add subscription; subsequent runs: trigger refresh)
```

---

## Curated Rules (`claude_rules.txt`)

Rules generated with Claude Code targeting modern ad technology not covered by standard filter lists:

| Category | What's targeted |
|----------|----------------|
| **Tracking parameters** | `utm_*`, `fbclid`, `gclid`, `msclkid`, `igshid` and 15 others — stripped from URLs without blocking content |
| **Identity graphs** | LiveRamp ATS, ID5, Tapad, Lotame, Neustar — cross-site audience profiling |
| **Viewability vendors** | IAS (Integral Ad Science), DoubleVerify, Moat/Oracle, Confiant |
| **Content analytics** | Parse.ly, Chartbeat, Comscore, Nielsen — audience tracking disguised as analytics |
| **Native ad networks** | TripleLift, GumGum, Connatix, Teads, Sharethrough, Yieldmo, Revcontent |
| **Anti-adblock services** | Admiral, Blockthrough/PageFair, Sourcepoint |
| **Cookie banners** | Cosmetic hiding for OneTrust, Cookiebot, Quantcast, Didomi, TrustArc, Sourcepoint CMP, Usercentrics — JS still runs so sites don't break |
| **Anti-adblock notices** | Hides "please disable your ad blocker" overlays |
| **Forbes** | Anti-adblock wall, quote interstitials, paywall overlays |
| **YouTube** | Ad slot elements, promoted videos, companion ads, Premium upsells |
| **Reddit** | Promoted posts (old + new Reddit / Shreddit), Premium upsells |
| **Twitch** | Ad manager elements, sponsored banners |
| **LinkedIn** | Sponsored post elements, ad banners |
| **Generic patterns** | `[data-ad]`, `[aria-label="Advertisement"]`, sticky/floating ad bars |

> Cookie banners are hidden cosmetically (CSS), not blocked at the network level. This means the consent banner disappears visually but the site's JavaScript continues to work — avoiding the broken-site experience that comes from blocking CMP CDN scripts.

---

## Requirements

- Python 3.10+
- A GitHub account with a **public** repository for hosting the filter list
  (AdGuard fetches the raw URL directly — private repos return 404)
- A GitHub Personal Access Token with `repo` scope
- Access to run scripts on the same host as AdGuard Home

### Home Assistant OS (HAOS) note

AdGuard Home on HAOS runs as an add-on with `host_network: true`. Its admin UI port is **dynamically assigned at startup** by the HAOS ingress system and is only accessible from the host itself (`127.0.0.1`), not from your LAN.

Set `adguard.host: "http://127.0.0.1:auto"` in `config.yaml`. The pipeline discovers the correct port at runtime by scanning local TCP listeners and probing each one for a valid AdGuard API response.

This means the script must run **on the HAOS host** (via SSH), not from a remote machine.

---

## Installation

### 1. Copy files to the HAOS host

Transfer the project files to your AdGuard host (e.g. via SSH + base64 transfer if SFTP is unavailable):

```bash
scp -r adguard_consolidator/ admin@your-haos-host:/home/admin/
```

Or copy individual files manually.

### 2. Create a Python virtual environment

HAOS uses a PEP 668 managed Python installation. A venv is required:

```bash
cd /home/admin/adguard_consolidator
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

### 3. Configure

Copy `config.yaml.example` to `config.yaml` and fill in your values:

```yaml
adguard:
  host: "http://127.0.0.1:auto"   # "auto" = discover dynamic port at runtime
                                   # or set a fixed URL: "http://192.168.1.x:3000"
  username: "your-adguard-username"
  password: "your-adguard-password"
  new_list_name: "Consolidated Master List"

github:
  token: "ghp_your_personal_access_token"   # needs repo scope
  owner: "your-github-username"
  repo: "your-filter-repo"                  # must be public
  branch: "main"
  file_path: "filters/consolidated.txt"

output:
  local_path: "output/consolidated.txt"     # local copy, gitignored

analysis:
  target_sites:                             # used only with --analyze (requires API key)
    - "https://www.forbes.com"
    - "https://www.reddit.com"
    - "https://www.twitch.tv"
    - "https://www.youtube.com"
  focus:
    - cosmetic
    - network
    - anti_adblock
    - cookie_popups
```

**`config.yaml` contains credentials. It is gitignored. Never commit it.**

### 4. Create the GitHub repo folder

In your GitHub repo, create the folder `filters/` with an empty `.gitkeep` file so the path exists before the first push.

---

## Usage

Run from the HAOS host in the project directory:

```bash
# Standard run: consolidate all source lists + push to GitHub + refresh AdGuard
venv/bin/python3 run.py --no-analyze

# Dry run: do everything except push to GitHub or touch AdGuard
venv/bin/python3 run.py --no-analyze --dry-run

# Include AI-powered site analysis (requires ANTHROPIC_API_KEY environment variable)
ANTHROPIC_API_KEY=sk-ant-... venv/bin/python3 run.py
```

### First run

On first run, the script:
1. Fetches and consolidates all source lists
2. Pushes the result to GitHub
3. Registers your GitHub raw URL as a new AdGuard Home filter subscription

After the first run, **disable the original source lists** in AdGuard Home. They remain registered (so the pipeline can still read their URLs), but only the consolidated list is active. This eliminates duplication in AdGuard's working set.

### Subsequent runs

The script detects that the list is already subscribed and triggers a refresh instead of re-registering. AdGuard re-downloads the updated list from GitHub.

> **Note:** The first response from `add_url` and `refresh` can take 30–120 seconds because AdGuard downloads the full list to validate it before responding. This is expected — the operation completes on AdGuard's side even if the HTTP client times out.

---

## File Structure

```
adguard-consolidator/
├── config.yaml          # Your config + credentials (gitignored — never commit)
├── config.yaml.example  # Template
├── run.py               # Master orchestration script
├── fetch_lists.py       # Pull source list URLs + rules from AdGuard Home API
├── consolidate.py       # Normalize, deduplicate, subsume, categorize
├── claude_rules.txt     # Curated modern ad-tech rules (committed, no credentials)
├── analyze_site.py      # Optional: AI-powered site analysis via Anthropic API
├── push_to_github.py    # Commit consolidated list to GitHub via API
├── push_to_adguard.py   # Register/refresh the list in AdGuard Home
├── requirements.txt     # Python dependencies (requests, pyyaml)
└── output/
    └── consolidated.txt # Local copy of the final list (gitignored)
```

---

## Scheduling

To keep the list fresh automatically, run on a cron schedule on the HAOS host.

From the HAOS SSH shell:

```bash
# Edit the host crontab
crontab -e

# Add a weekly refresh (every Sunday at 03:00)
0 3 * * 0 cd /home/admin/adguard_consolidator && venv/bin/python3 run.py --no-analyze >> /tmp/adguard_consolidator.log 2>&1
```

AdGuard Home also auto-refreshes subscribed lists on its own schedule (default: every 3 days) — but that only re-downloads the current GitHub file. Running this script is what updates the file with fresh rules from all source lists.

---

## Source List Strategy

The pipeline reads from **all** filter lists registered in AdGuard Home — both enabled and disabled. This means you can keep your original source lists in AdGuard's list for reference (or to re-enable if needed) while only having the consolidated list active for filtering.

The pipeline automatically excludes its own consolidated list from the fetch to prevent a circular self-reference.

---

## Troubleshooting

**`reading from url: got status code 404`** when registering with AdGuard
→ Your GitHub repository is private. AdGuard fetches the raw URL directly and needs public access.

**`Could not discover AdGuard Home admin port`**
→ The HAOS ingress port changes on every restart. The discovery relies on `netstat -tln`. Run the script again after a restart; if it still fails, check that the AdGuard add-on is running.

**`externally-managed-environment` on pip install**
→ HAOS uses PEP 668 managed Python. Use a virtual environment: `python3 -m venv venv && venv/bin/pip install -r requirements.txt`

**`Read timed out` on refresh**
→ This is expected for large lists. AdGuard is still downloading in the background. The operation completes on AdGuard's side — check the rule count in the AdGuard UI after a minute.

---

## Built with Claude Code

This pipeline was developed and deployed with [Claude Code](https://claude.ai/claude-code) (Anthropic).

Claude contributed:
- Analysing the project structure and designing the HAOS integration
- Implementing dynamic AdGuard port discovery via runtime `netstat` scanning
- Developing the intelligent consolidation algorithm (subdomain subsumption, hosts/network dedup)
- Deploying the pipeline to HAOS over SSH, including file transfer without SFTP and Python venv setup under PEP 668
- Generating the curated `claude_rules.txt` ruleset for modern programmatic ad technology
- Debugging the GitHub private repo 404, AdGuard API timeout behaviour, and CMP cosmetic vs network blocking tradeoffs
- End-to-end testing: 31 source lists → 2,093,203 lines → 1,434,766 unique rules, published and active

---

## License

MIT
