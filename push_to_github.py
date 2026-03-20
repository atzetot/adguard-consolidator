"""
push_to_github.py
Commits and pushes the consolidated filter list to your GitHub repo.
AdGuard Home will subscribe to the raw GitHub URL.
"""

import base64
import requests
import yaml
from pathlib import Path
from datetime import datetime


def load_config():
    with open(Path(__file__).parent / "config.yaml") as f:
        return yaml.safe_load(f)


def get_raw_github_url(cfg: dict) -> str:
    """Returns the raw URL AdGuard Home should subscribe to."""
    g = cfg["github"]
    return f"https://raw.githubusercontent.com/{g['owner']}/{g['repo']}/{g['branch']}/{g['file_path']}"


def push_to_github(content: str, cfg: dict = None) -> str:
    """
    Push filter list content to GitHub.
    Returns the raw URL of the published file.
    """
    if cfg is None:
        cfg = load_config()

    g = cfg["github"]
    token = g["token"]
    owner = g["owner"]
    repo = g["repo"]
    branch = g["branch"]
    file_path = g["file_path"]

    api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json",
    }

    # Check if file already exists (need its SHA to update)
    sha = None
    try:
        resp = requests.get(api_url, headers=headers, params={"ref": branch})
        if resp.status_code == 200:
            sha = resp.json().get("sha")
            print(f"[github] Existing file found, will update (sha: {sha[:8]}...)")
        else:
            print("[github] No existing file, will create new")
    except Exception as e:
        print(f"[github] Could not check existing file: {e}")

    # Encode content
    encoded = base64.b64encode(content.encode("utf-8")).decode("utf-8")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    payload = {
        "message": f"chore: update consolidated filter list [{now}]",
        "content": encoded,
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha

    resp = requests.put(api_url, headers=headers, json=payload)

    if resp.status_code in (200, 201):
        raw_url = get_raw_github_url(cfg)
        print(f"[github] ✓ Published successfully")
        print(f"[github] Raw URL: {raw_url}")
        return raw_url
    else:
        raise RuntimeError(f"GitHub push failed: {resp.status_code} — {resp.text}")


if __name__ == "__main__":
    cfg = load_config()
    test_content = "! Test filter list\n||ads.example.com^\n##.ad-banner\n"
    url = push_to_github(test_content, cfg)
    print(f"\nAdGuard Home subscribe URL:\n{url}")
