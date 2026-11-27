"""CLI entrypoint for SpecMesh."""

from __future__ import annotations

import argparse
import json
import time
import webbrowser
from pathlib import Path

from specmesh.engine import SpecMesh, SpecMeshConfig
from specmesh.outputs import format_questionnaire_markdown, format_sarif, format_terminal
from specmesh.visualizer import render_graph_html, render_mermaid_flowchart


def _ensure_gitignore(repo: Path) -> bool:
    """Append '.specmesh/' to .gitignore if .gitignore or .git exists and entry is missing."""
    gitignore = repo / ".gitignore"
    if not gitignore.exists() and not (repo / ".git").exists():
        return False

    existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    lines = [line.strip() for line in existing.splitlines()]
    if ".specmesh/" in lines or ".specmesh" in lines:
        return False

    prefix = "" if (not existing or existing.endswith("\n")) else "\n"
    gitignore.write_text(f"{existing}{prefix}.specmesh/\n", encoding="utf-8")
    return True


def _cmd_init(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    cfg_path = repo / "specmesh.yaml"
    if not cfg_path.exists() or args.force:
        cfg_path.write_text(SpecMeshConfig().to_yaml(), encoding="utf-8")
        print(f"Initialized SpecMesh config at {cfg_path}")
    else:
        print(f"SpecMesh config already exists at {cfg_path}")
    if not getattr(args, "no_gitignore", False) and _ensure_gitignore(repo):
        print(f"Added .specmesh/ to {repo / '.gitignore'}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    mesh = SpecMesh(repo)
    report = mesh.check(
        scope_prefixes=getattr(args, "scope", None),
        changed_only=getattr(args, "changed", False),
    )

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")

    if args.sarif_out:
        sarif_p = Path(args.sarif_out)
        sarif_p.parent.mkdir(parents=True, exist_ok=True)
        sarif_p.write_text(json.dumps(format_sarif(report), indent=2) + "\n", encoding="utf-8")

    if args.questionnaire_out:
        q_p = Path(args.questionnaire_out)
        q_p.parent.mkdir(parents=True, exist_ok=True)
        q_p.write_text(format_questionnaire_markdown(report), encoding="utf-8")

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2))
    elif args.format == "sarif":
        print(json.dumps(format_sarif(report), indent=2))
    else:
        print(format_terminal(report))

    return 0 if report.passed else 2


def _cmd_questionnaire(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    report = SpecMesh(repo).check(
        scope_prefixes=getattr(args, "scope", None),
        changed_only=getattr(args, "changed", False),
    )
    md = format_questionnaire_markdown(report)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(md, encoding="utf-8")
        print(f"Wrote Refinement Gap Questionnaire to {out_p}")
    else:
        print(md)
    return 0


def _snapshot_mtimes(mesh: SpecMesh) -> dict[Path, int]:
    snap: dict[Path, int] = {}
    cfg = mesh.repo_root / "specmesh.yaml"
    if cfg.exists():
        snap[cfg] = cfg.stat().st_mtime_ns
    for art in mesh.discover_artifacts():
        p = mesh.repo_root / art.path
        if p.exists():
            snap[p] = p.stat().st_mtime_ns
    return snap


def _cmd_watch(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    mesh = SpecMesh(repo)
    last_snap: dict[Path, int] | None = None
    iterations = 0
    max_iter = getattr(args, "max_iterations", None)

    print(f"Watching {repo} for specification changes (Ctrl+C to stop)...")
    try:
        while True:
            current_snap = _snapshot_mtimes(mesh)
            if last_snap is None or current_snap != last_snap:
                last_snap = current_snap
                report = mesh.check(
                    scope_prefixes=getattr(args, "scope", None),
                    changed_only=getattr(args, "changed", False),
                )
                ts = time.strftime("%H:%M:%S")
                print(f"\n[{ts}] {format_terminal(report)}")
            iterations += 1
            if max_iter is not None and iterations >= max_iter:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped SpecMesh watch.")
    return 0


def _cmd_graph(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    mesh = SpecMesh(repo)
    _, graph = mesh.build_graph()
    report = mesh.check(
        scope_prefixes=getattr(args, "scope", None),
        changed_only=getattr(args, "changed", False),
    )

    if args.format == "mermaid":
        content = render_mermaid_flowchart(graph)
        default_out = repo / ".specmesh" / "graph.mmd"
    else:
        content = render_graph_html(graph, report)
        default_out = repo / ".specmesh" / "graph.html"

    out_path = Path(args.out).resolve() if args.out else default_out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    print(f"Wrote SpecMesh {args.format} graph to {out_path}")

    if getattr(args, "open", False) and args.format == "html":
        webbrowser.open(out_path.as_uri())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="specmesh",
        description="Deterministic Cross-Artifact Semantic Coherence & Pre-Refinement Gate for System Analysts",
    )
    parser.add_argument("-i", "--init", action="store_true", help="Shortcut for 'specmesh init'")
    parser.add_argument("-c", "--check", action="store_true", help="Shortcut for 'specmesh check'")
    parser.add_argument(
        "-q", "--questionnaire", action="store_true", help="Shortcut for 'specmesh questionnaire'"
    )
    parser.add_argument("-w", "--watch", action="store_true", help="Shortcut for 'specmesh watch'")
    parser.add_argument("-g", "--graph", action="store_true", help="Shortcut for 'specmesh graph'")
    parser.add_argument("--repo", default=".", help="Repository root for shortcut flags")
    parser.add_argument("--scope", action="append", default=None, help="Filter to path prefix(es)")
    parser.add_argument("--changed", action="store_true", help="Filter to git-changed files")
    sub = parser.add_subparsers(dest="subcommand", required=False)

    p_init = sub.add_parser("init", aliases=["i"], help="Create default specmesh.yaml")
    p_init.add_argument("--repo", default=".")
    p_init.add_argument("--force", action="store_true")
    p_init.add_argument("--no-gitignore", action="store_true", help="Do not update .gitignore")
    p_init.set_defaults(func=_cmd_init)

    p_check = sub.add_parser(
        "check", aliases=["c"], help="Run deterministic cross-artifact coherence check"
    )
    p_check.add_argument("--repo", default=".")
    p_check.add_argument("--scope", action="append", default=None, help="Filter findings to path prefix(es)")
    p_check.add_argument("--changed", action="store_true", help="Filter findings to git-changed files")
    p_check.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    p_check.add_argument("--json-out", default=None, help="Write specmesh-report.json")
    p_check.add_argument("--sarif-out", default=None, help="Write specmesh.sarif")
    p_check.add_argument("--questionnaire-out", default=None, help="Write refinement questionnaire .md")
    p_check.set_defaults(func=_cmd_check)

    p_q = sub.add_parser(
        "questionnaire", aliases=["q"], help="Generate Refinement Gap Questionnaire"
    )
    p_q.add_argument("--repo", default=".")
    p_q.add_argument("--scope", action="append", default=None, help="Filter questions to path prefix(es)")
    p_q.add_argument("--changed", action="store_true", help="Filter questions to git-changed files")
    p_q.add_argument("--out", default=None)
    p_q.set_defaults(func=_cmd_questionnaire)

    p_w = sub.add_parser("watch", aliases=["w"], help="Watch artifacts and re-run check on save")
    p_w.add_argument("--repo", default=".")
    p_w.add_argument("--scope", action="append", default=None)
    p_w.add_argument("--changed", action="store_true")
    p_w.add_argument("--interval", type=float, default=1.0, help="Polling interval in seconds")
    p_w.add_argument("--max-iterations", type=int, default=None, help=argparse.SUPPRESS)
    p_w.set_defaults(func=_cmd_watch)

    p_g = sub.add_parser("graph", aliases=["g"], help="Export interactive HTML or Mermaid architecture graph")
    p_g.add_argument("--repo", default=".")
    p_g.add_argument("--format", choices=["html", "mermaid"], default="html")
    p_g.add_argument("--out", default=None, help="Output file path (default: .specmesh/graph.html)")
    p_g.add_argument("--scope", action="append", default=None)
    p_g.add_argument("--changed", action="store_true")
    p_g.add_argument("--open", action="store_true", help="Open generated HTML graph in browser")
    p_g.set_defaults(func=_cmd_graph)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if hasattr(args, "func"):
        return int(args.func(args))
    if args.init:
        args.force = False
        return _cmd_init(args)
    if args.check:
        args.format = "text"
        args.json_out = None
        args.sarif_out = None
        args.questionnaire_out = None
        return _cmd_check(args)
    if args.questionnaire:
        args.out = None
        return _cmd_questionnaire(args)
    if args.watch:
        args.interval = 1.0
        args.max_iterations = None
        return _cmd_watch(args)
    if args.graph:
        args.format = "html"
        args.out = None
        args.open = False
        return _cmd_graph(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
