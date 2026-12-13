import argparse
import json
from pathlib import Path

from .store import GraphStore, project_mentions


def main():
    parser = argparse.ArgumentParser(description="Build or inspect a local concept-evidence graph")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="Project candidate mentions from a Docling SQLite database")
    build.add_argument("--source-db", type=Path, required=True)
    build.add_argument("--graph-db", type=Path, required=True)
    show = sub.add_parser("map", help="List source/page candidates for a concept or person")
    show.add_argument("--graph-db", type=Path, required=True)
    show.add_argument("--entity", required=True)
    args = parser.parse_args()
    graph = GraphStore(args.graph_db)
    if args.command == "build":
        print(json.dumps(project_mentions(args.source_db, graph), indent=2))
    else:
        print(json.dumps(graph.evidence_map(args.entity), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
