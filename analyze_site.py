"""
analyze_site.py
Uses Claude AI to analyze websites and propose new AdGuard filter rules.
Focuses on: cosmetic filters, network blocks, anti-adblock bypass, cookie popups.
"""

import requests
import json
import re
from urllib.parse import urlparse


ANTHROPIC_API = "https://api.anthropic.com/v1/messages"
MODEL = "claude-sonnet-4-20250514"


ANALYSIS_PROMPT = """You are an expert AdGuard filter list author. Analyze the following website HTML/content and propose specific AdGuard filter rules.

Website URL: {url}
Page content (truncated): 
{content}

Your job:
1. Identify ads, trackers, cookie consent banners, anti-adblock walls, and annoying UI elements
2. Write precise AdGuard/uBlock Origin compatible filter rules for each finding

Focus on these categories:
- **Network filters**: Block ad/tracker network requests (||domain.com^, ||domain.com/path^$type)
- **Cosmetic filters**: Hide ad elements (example.com##.ad-class, example.com##div[id^="ad"])
- **Cookie/consent popups**: Hide or bypass GDPR banners
- **Anti-adblock bypass**: Suppress "please disable adblock" messages

Rules to follow:
- Be specific — anchor rules to the domain where possible
- Use attribute selectors when class names look auto-generated
- For network rules, specify $third-party or $script when appropriate
- Do NOT propose rules already common in EasyList/uBlock default lists (no need to duplicate)
- Focus on site-specific rules that general lists miss

Respond ONLY with valid JSON, no markdown, no explanation outside the JSON:
{{
  "site": "{url}",
  "findings": [
    {{
      "category": "cosmetic|network|cookie_popup|anti_adblock",
      "description": "what was found",
      "rule": "the exact AdGuard filter rule",
      "confidence": "high|medium|low"
    }}
  ]
}}"""


def fetch_page_content(url: str, max_chars: int = 8000) -> str:
    """Fetch page HTML, truncated for analysis."""
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.text[:max_chars]
    except Exception as e:
        print(f"  ✗ Could not fetch {url}: {e}")
        return ""


def analyze_with_claude(url: str, content: str) -> list[dict]:
    """Send page content to Claude for filter rule analysis."""
    prompt = ANALYSIS_PROMPT.format(url=url, content=content[:6000])

    payload = {
        "model": MODEL,
        "max_tokens": 1000,
        "messages": [{"role": "user", "content": prompt}],
        "tools": [{"type": "web_search_20250305", "name": "web_search"}]
    }

    try:
        resp = requests.post(
            ANTHROPIC_API,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        resp.raise_for_status()
        data = resp.json()

        # Extract text content from response
        text = ""
        for block in data.get("content", []):
            if block.get("type") == "text":
                text += block.get("text", "")

        # Strip markdown fences if present
        text = re.sub(r"```json|```", "", text).strip()
        parsed = json.loads(text)
        return parsed.get("findings", [])

    except json.JSONDecodeError as e:
        print(f"  ✗ Could not parse Claude response for {url}: {e}")
        return []
    except Exception as e:
        print(f"  ✗ Claude API error for {url}: {e}")
        return []


def analyze_sites(sites: list[str], focus: list[str] = None) -> list[str]:
    """
    Analyze a list of sites and return proposed AdGuard rules.
    Returns list of rule strings ready to append to consolidated list.
    """
    all_proposed_rules = []
    category_map = {
        "cosmetic":     "Cosmetic Filters",
        "network":      "Network Filters",
        "cookie_popup": "Cookie/Consent Popups",
        "anti_adblock": "Anti-Adblock Bypass",
    }

    for url in sites:
        print(f"\n[analyze] Scanning: {url}")
        content = fetch_page_content(url)
        if not content:
            continue

        findings = analyze_with_claude(url, content)
        domain = urlparse(url).netloc

        if findings:
            print(f"  → {len(findings)} findings")
            all_proposed_rules.append(f"\n! === {domain} (AI-analyzed) ===")
            for f in findings:
                cat_label = category_map.get(f.get("category", "other"), "Other")
                confidence = f.get("confidence", "?")
                desc = f.get("description", "")
                rule = f.get("rule", "").strip()

                if rule:
                    all_proposed_rules.append(f"! [{cat_label}] [{confidence}] {desc}")
                    all_proposed_rules.append(rule)
        else:
            print(f"  → No findings")

    return all_proposed_rules


if __name__ == "__main__":
    import yaml
    from pathlib import Path

    with open(Path(__file__).parent / "config.yaml") as f:
        cfg = yaml.safe_load(f)

    sites = cfg["analysis"]["target_sites"]
    rules = analyze_sites(sites)
    print(f"\n\nProposed rules ({len(rules)} lines):")
    for r in rules:
        print(r)
