"""
run.py
Master script — runs the full AdGuard consolidation + AI analysis pipeline.

Usage:
    python run.py                  # Full run (consolidate + analyze + push)
    python run.py --no-analyze     # Skip AI site analysis
    python run.py --analyze-only   # Only run AI analysis, append to existing
    python run.py --dry-run        # Run everything but don't push to GitHub/AdGuard
"""

import argparse
import yaml
from pathlib import Path

from fetch_lists import fetch_all_rules, load_config
from consolidate import consolidate, build_output
from analyze_site import analyze_sites
from push_to_github import push_to_github, get_raw_github_url
from push_to_adguard import add_filter_list


def save_local(content: str, cfg: dict):
    out_path = Path(cfg["output"]["local_path"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    print(f"[output] Local copy saved: {out_path}")


def print_stats(stats: dict):
    print("\n" + "="*50)
    print("  CONSOLIDATION STATS")
    print("="*50)
    print(f"  Total input lines:      {stats['total_input']:,}")
    print(f"  After normalization:    {stats['after_normalize']:,}")
    print(f"  Exact duplicates:       {stats['duplicates_removed']:,}")
    print(f"  Subsumed subdomains:    {stats.get('subsumed_removed', 0):,}")
    print(f"  Redundant hosts:        {stats.get('hosts_deduped', 0):,}")
    print(f"  Final unique rules:     {stats['final_count']:,}")
    print("\n  By category:")
    for cat, count in sorted(stats["by_category"].items(), key=lambda x: -x[1]):
        print(f"    {cat:<20} {count:,}")
    print("="*50 + "\n")


def main():
    parser = argparse.ArgumentParser(description="AdGuard Filter Consolidator")
    parser.add_argument("--no-analyze",   action="store_true", help="Skip AI site analysis")
    parser.add_argument("--analyze-only", action="store_true", help="Only run AI analysis")
    parser.add_argument("--dry-run",      action="store_true", help="Don't push to GitHub/AdGuard")
    args = parser.parse_args()

    print("\n🛡️  AdGuard Consolidator starting...\n")
    cfg = load_config()

    # ── STEP 1: Fetch all lists ──────────────────────────────────────────────
    if not args.analyze_only:
        print("── Step 1: Fetching filter lists from AdGuard Home ──")
        all_rules, custom_rules = fetch_all_rules(cfg)

        # ── STEP 2: Consolidate ─────────────────────────────────────────────
        print("\n── Step 2: Consolidating & deduplicating rules ──")
        final_rules, stats = consolidate(all_rules, custom_rules)
        print_stats(stats)
    else:
        final_rules = []

    # ── STEP 3: AI Analysis ─────────────────────────────────────────────────
    ai_rules = []
    if not args.no_analyze:
        sites = cfg["analysis"]["target_sites"]
        print(f"── Step 3: AI analysis of {len(sites)} sites ──")
        ai_rules = analyze_sites(sites, cfg["analysis"].get("focus", []))
        print(f"\n[analyze] {len(ai_rules)} proposed rule lines generated")
    else:
        print("── Step 3: AI analysis skipped (--no-analyze) ──")

    # ── STEP 4: Build output ─────────────────────────────────────────────────
    print("\n── Step 4: Building output ──")
    # Load curated Claude-generated rules if present
    claude_rules_path = Path(__file__).parent / "claude_rules.txt"
    curated_rules = []
    if claude_rules_path.exists():
        curated_rules = [l.rstrip() for l in claude_rules_path.read_text(encoding="utf-8").splitlines()]
        print(f"[output] Loaded {len([r for r in curated_rules if r and not r.startswith('!')])} curated Claude rules")
    extra_rules = curated_rules + ai_rules
    content = build_output(final_rules, extra_rules)
    save_local(content, cfg)

    # ── STEP 5: Push to GitHub ───────────────────────────────────────────────
    if not args.dry_run:
        print("\n── Step 5: Pushing to GitHub ──")
        raw_url = push_to_github(content, cfg)

        # ── STEP 6: Register with AdGuard Home ──────────────────────────────
        print("\n── Step 6: Registering with AdGuard Home ──")
        add_filter_list(raw_url, cfg)

        print(f"\n✅ Done! Subscribe AdGuard Home to:\n   {raw_url}\n")
    else:
        print("\n── Steps 5-6 skipped (--dry-run) ──")
        raw_url = get_raw_github_url(cfg)
        print(f"\n[dry-run] Would publish to: {raw_url}")
        print(f"\n✅ Dry run complete. Output saved locally.\n")


if __name__ == "__main__":
    main()
