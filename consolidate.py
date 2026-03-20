"""
consolidate.py
Deduplicates, normalizes, and categorizes AdGuard Home filter rules.
Handles AdGuard syntax: ||domain^, ##element, #@#exception, @@whitelist, etc.
"""

import re
from collections import defaultdict
from datetime import datetime


# Rule category patterns (order matters)
CATEGORIES = {
    "whitelist":      re.compile(r"^@@"),
    "cosmetic":       re.compile(r"##|#@#|#\$#|#@\$#"),
    "network_block":  re.compile(r"^\|\|.*\^"),
    "hosts":          re.compile(r"^(0\.0\.0\.0|127\.0\.0\.1)\s+\S+"),
    "comment":        re.compile(r"^\s*[#!]"),
    "blank":          re.compile(r"^\s*$"),
}

# Matches plain ||domain^ with no path and no options — safest to subsume
_PLAIN_NETWORK_RE = re.compile(r'^\|\|([a-zA-Z0-9][a-zA-Z0-9.\-]+)\^$')
# Matches hosts-file entries
_HOSTS_RE = re.compile(r'^(?:0\.0\.0\.0|127\.0\.0\.1)\s+(\S+)')


def classify_rule(rule: str) -> str:
    for category, pattern in CATEGORIES.items():
        if pattern.search(rule):
            return category
    return "other"


def normalize_rule(rule: str) -> str:
    """Strip trailing whitespace/CR, lowercase domain parts."""
    rule = rule.rstrip()
    # Normalize hosts-file entries: ensure single space
    if re.match(r"^(0\.0\.0\.0|127\.0\.0\.1)\s+", rule):
        parts = rule.split()
        rule = f"{parts[0]} {parts[1].lower()}"
    return rule


def is_meaningful(rule: str) -> bool:
    """Filter out blank lines and pure comment lines."""
    stripped = rule.strip()
    if not stripped:
        return False
    if stripped.startswith("!") or stripped.startswith("#"):
        return False
    return True


def _get_parent_domains(domain: str) -> list[str]:
    """Return all parent domains (stops before bare TLD).
    e.g. ads.sub.example.com → ['sub.example.com', 'example.com']
    """
    parts = domain.split('.')
    return ['.'.join(parts[i:]) for i in range(1, len(parts) - 1)]


def subsume_network_rules(rules: list[str]) -> tuple[list[str], int]:
    """Remove ||sub.example.com^ rules that are made redundant by a plain ||example.com^ rule.

    Only plain rules (no path, no options) are considered for both parent and child,
    so we never incorrectly drop rules with modifiers like $important or $third-party.
    """
    # Build the set of all plainly-blocked domains
    plain_blocked: set[str] = set()
    for rule in rules:
        m = _PLAIN_NETWORK_RE.match(rule)
        if m:
            plain_blocked.add(m.group(1).lower())

    kept, removed = [], 0
    for rule in rules:
        m = _PLAIN_NETWORK_RE.match(rule)
        if m:
            domain = m.group(1).lower()
            if any(p in plain_blocked for p in _get_parent_domains(domain)):
                removed += 1
                continue
        kept.append(rule)
    return kept, removed


def remove_redundant_hosts(network_rules: list[str], hosts_rules: list[str]) -> tuple[list[str], int]:
    """Remove hosts-file entries whose domain is already covered by a network_block rule."""
    # Build plain-blocked set from network rules
    plain_blocked: set[str] = set()
    for rule in network_rules:
        m = _PLAIN_NETWORK_RE.match(rule)
        if m:
            plain_blocked.add(m.group(1).lower())

    kept, removed = [], 0
    for rule in hosts_rules:
        m = _HOSTS_RE.match(rule)
        if m:
            domain = m.group(1).lower()
            candidates = [domain] + _get_parent_domains(domain)
            if any(d in plain_blocked for d in candidates):
                removed += 1
                continue
        kept.append(rule)
    return kept, removed


def consolidate(all_rules: list[str], custom_rules: list[str]) -> tuple[list[str], dict]:
    """
    Merge, deduplicate, and sort all rules.
    Returns:
        final_rules: deduplicated list ready to write
        stats: summary statistics
    """
    combined = all_rules + custom_rules
    total_input = len(combined)

    normalized = [normalize_rule(r) for r in combined]
    meaningful = [r for r in normalized if is_meaningful(r)]

    # Deduplicate preserving order
    seen = set()
    unique = []
    for rule in meaningful:
        key = rule.lower()  # case-insensitive dedup
        if key not in seen:
            seen.add(key)
            unique.append(rule)

    # Categorize
    by_category = defaultdict(list)
    for rule in unique:
        cat = classify_rule(rule)
        by_category[cat].append(rule)

    # ── Intelligent reduction ────────────────────────────────────────────────
    # 1. Subdomain subsumption: remove ||sub.example.com^ covered by ||example.com^
    network_rules, subsumed_count = subsume_network_rules(by_category.get("network_block", []))
    by_category["network_block"] = network_rules

    # 2. Hosts dedup: remove 0.0.0.0 example.com when ||example.com^ already blocks it
    hosts_rules, hosts_removed = remove_redundant_hosts(
        by_category.get("network_block", []),
        by_category.get("hosts", [])
    )
    by_category["hosts"] = hosts_rules

    # Build final sorted output by category
    final_rules = []
    order = ["network_block", "cosmetic", "whitelist", "hosts", "other"]
    for cat in order:
        rules_in_cat = sorted(by_category.get(cat, []))
        final_rules.extend(rules_in_cat)

    stats = {
        "total_input":        total_input,
        "after_normalize":    len(meaningful),
        "duplicates_removed": len(meaningful) - len(unique),
        "subsumed_removed":   subsumed_count,
        "hosts_deduped":      hosts_removed,
        "final_count":        len(final_rules),
        "by_category":        {k: len(v) for k, v in by_category.items()},
    }

    return final_rules, stats


def build_output(rules: list[str], extra_rules: list[str] = None) -> str:
    """Wrap rules in a properly formatted AdGuard filter list."""
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    header = f"""! Title: Consolidated Master Filter List
! Description: Auto-generated by AdGuard Consolidator
! Last modified: {now}
! Homepage: https://github.com/your-repo
!
"""
    all_rules = rules + (extra_rules or [])
    return header + "\n".join(all_rules) + "\n"


if __name__ == "__main__":
    # Quick test
    sample = [
        "||ads.example.com^",
        "||ads.example.com^",   # duplicate
        "##.ad-banner",
        "@@||safe.example.com^",
        "",
        "! comment line",
        "0.0.0.0 tracker.net",
    ]
    rules, stats = consolidate(sample, [])
    print("Stats:", stats)
    print("Rules:", rules)
