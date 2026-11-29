import argparse
import json
from pathlib import Path

from .pipeline import discover


def main():
    parser = argparse.ArgumentParser(description="Search public scholarly metadata")
    parser.add_argument("--query", required=True, help="Public topic words only; no private text")
    parser.add_argument("--env-file", type=Path, help="Ignored local file with named API keys")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--providers", default="openalex,core")
    parser.add_argument("--check-zotero", action="store_true")
    parser.add_argument("--verify-crossref", action="store_true")
    args = parser.parse_args()
    providers = tuple(p.strip() for p in args.providers.split(",") if p.strip())
    report = discover(args.query, env_file=args.env_file, providers=providers,
                      limit=args.limit, check_zotero=args.check_zotero,
                      verify_crossref=args.verify_crossref)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"candidate_count": len(report["candidates"]),
                      "zotero_matches": sum(bool(x["zotero_matches"]) for x in report["candidates"]),
                      "provider_errors": report["errors"], "status": report["status"]}))


if __name__ == "__main__":
    main()
