"""
push_to_adguard.py
Registers the GitHub-hosted consolidated filter list
as a new custom filter subscription in AdGuard Home.
"""

import requests
import yaml
from pathlib import Path


def load_config():
    with open(Path(__file__).parent / "config.yaml") as f:
        return yaml.safe_load(f)


def get_adguard_session(cfg):
    from fetch_lists import resolve_adguard_host
    session = requests.Session()
    session.auth = (cfg["adguard"]["username"], cfg["adguard"]["password"])
    if "_resolved_host" not in cfg["adguard"]:
        cfg["adguard"]["_resolved_host"] = resolve_adguard_host(cfg)
    return session


def list_exists(session, cfg, raw_url: str) -> bool:
    """Check if this URL is already subscribed."""
    resp = session.get(f"{cfg['adguard']['_resolved_host']}/control/filtering/status")
    resp.raise_for_status()
    filters = resp.json().get("filters", [])
    return any(f.get("url") == raw_url for f in filters)


def add_filter_list(raw_url: str, cfg: dict = None):
    """Add the consolidated list as a new AdGuard Home filter subscription."""
    if cfg is None:
        cfg = load_config()

    session = get_adguard_session(cfg)

    if list_exists(session, cfg, raw_url):
        print(f"[adguard] List already subscribed, triggering refresh...")
        refresh_filter_lists(session, cfg)
        return

    payload = {
        "name": cfg["adguard"]["new_list_name"],
        "url": raw_url,
    }

    resp = session.post(
        f"{cfg['adguard']['_resolved_host']}/control/filtering/add_url",
        json=payload,
        timeout=120  # AdGuard downloads the full list to validate before responding
    )

    if resp.status_code == 200:
        print(f"[adguard] ✓ Filter list added: {cfg['adguard']['new_list_name']}")
        print(f"[adguard] URL: {raw_url}")
        refresh_filter_lists(session, cfg)
    else:
        raise RuntimeError(f"AdGuard add_url failed: {resp.status_code} — {resp.text}")


def refresh_filter_lists(session, cfg):
    """Tell AdGuard Home to re-download all filter lists."""
    resp = session.post(
        f"{cfg['adguard']['_resolved_host']}/control/filtering/refresh",
        json={"whitelist": False},
        timeout=120  # downloading 1M+ rules takes time
    )
    if resp.status_code == 200:
        print("[adguard] ✓ Filter lists refreshed")
    else:
        print(f"[adguard] ⚠ Refresh returned {resp.status_code}")


if __name__ == "__main__":
    cfg = load_config()
    from push_to_github import get_raw_github_url
    raw_url = get_raw_github_url(cfg)
    add_filter_list(raw_url, cfg)
