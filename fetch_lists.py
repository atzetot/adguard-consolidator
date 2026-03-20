"""
fetch_lists.py
Pulls all active filter list URLs from AdGuard Home,
downloads each list, and returns the raw rules.
"""

import subprocess
import requests
import yaml
from pathlib import Path


def load_config():
    with open(Path(__file__).parent / "config.yaml") as f:
        return yaml.safe_load(f)


def discover_adguard_port(username: str, password: str) -> int:
    """
    Discover AdGuard Home's dynamic admin port.
    On HAOS, AdGuard runs with host_network and the ingress system assigns
    a random local port (127.0.0.1 only) that changes on restart.
    We find it by testing all 127.0.0.1 ports from netstat.
    """
    try:
        result = subprocess.run(["netstat", "-tln"], capture_output=True, text=True, timeout=5)
        for line in result.stdout.splitlines():
            if "127.0.0.1:" not in line:
                continue
            parts = line.split()
            if len(parts) < 4:
                continue
            addr = parts[3]
            try:
                port = int(addr.split(":")[1])
            except (IndexError, ValueError):
                continue
            try:
                r = requests.get(
                    f"http://127.0.0.1:{port}/control/status",
                    auth=(username, password),
                    timeout=1,
                )
                if r.status_code == 200 and r.json().get("running"):
                    print(f"[adguard] Discovered admin port: {port}")
                    return port
            except Exception:
                continue
    except Exception as e:
        print(f"[adguard] Port discovery failed: {e}")
    raise RuntimeError("Could not discover AdGuard Home admin port")


def resolve_adguard_host(cfg: dict) -> str:
    """Return the AdGuard base URL, discovering the port if host contains 'auto'."""
    host = cfg["adguard"]["host"]
    if "auto" in host:
        port = discover_adguard_port(cfg["adguard"]["username"], cfg["adguard"]["password"])
        return f"http://127.0.0.1:{port}"
    return host.rstrip("/")


def get_adguard_session(cfg):
    session = requests.Session()
    session.auth = (cfg["adguard"]["username"], cfg["adguard"]["password"])
    cfg["adguard"]["_resolved_host"] = resolve_adguard_host(cfg)
    return session


def fetch_filter_list_urls(session, cfg):
    """Get all source filter lists from AdGuard Home (enabled AND disabled).

    Fetches all lists so the pipeline works correctly even when source lists
    are disabled in AdGuard (i.e. only the consolidated list is active).
    Excludes our own consolidated list to prevent a circular self-reference.
    """
    url = f"{cfg['adguard']['_resolved_host']}/control/filtering/status"
    resp = session.get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    filters = data.get("filters", [])
    custom_rules = data.get("user_rules", [])

    # Build the URL of our own consolidated list so we can exclude it
    gh = cfg.get("github", {})
    consolidated_url = (
        f"https://raw.githubusercontent.com/{gh.get('owner')}"
        f"/{gh.get('repo')}/{gh.get('branch', 'main')}/{gh.get('file_path')}"
    )

    source_lists = [f for f in filters if f.get("url") != consolidated_url]
    enabled_count = sum(1 for f in source_lists if f.get("enabled"))
    print(f"[fetch] Found {len(source_lists)} source filter lists ({enabled_count} enabled, {len(source_lists) - enabled_count} disabled)")
    return source_lists, custom_rules


def download_list(url: str) -> list[str]:
    """Download a filter list and return its lines."""
    try:
        resp = requests.get(url, timeout=30, headers={"User-Agent": "AdGuard-Consolidator/1.0"})
        resp.raise_for_status()
        lines = resp.text.splitlines()
        print(f"  ✓ {url[:70]}... ({len(lines)} lines)")
        return lines
    except Exception as e:
        print(f"  ✗ Failed to download {url}: {e}")
        return []


def fetch_all_rules(cfg=None) -> tuple[list[str], list[str]]:
    """
    Returns:
        all_downloaded_rules: rules from all subscribed lists
        custom_rules: rules typed directly into AdGuard Home UI
    """
    if cfg is None:
        cfg = load_config()

    session = get_adguard_session(cfg)
    filters, custom_rules = fetch_filter_list_urls(session, cfg)

    all_rules = []
    for f in filters:
        list_url = f.get("url", "")
        if list_url:
            rules = download_list(list_url)
            all_rules.extend(rules)

    print(f"[fetch] Total raw lines downloaded: {len(all_rules)}")
    print(f"[fetch] Custom rules in AdGuard UI: {len(custom_rules)}")
    return all_rules, custom_rules


if __name__ == "__main__":
    cfg = load_config()
    rules, custom = fetch_all_rules(cfg)
    print(f"\nTotal rules fetched: {len(rules) + len(custom)}")
