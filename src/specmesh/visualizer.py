"""Interactive HTML & Mermaid visualizer for SpecMesh SemanticArchitectureGraph."""

from __future__ import annotations

import json
import re
from typing import Any

from specmesh.graph import SemanticArchitectureGraph
from specmesh.models import CheckReport, Severity


def build_graph_payload(
    graph: SemanticArchitectureGraph, report: CheckReport
) -> dict[str, Any]:
    """Build deduplicated node/edge/finding payload for interactive visualization."""
    findings_by_artifact: dict[str, list[dict[str, Any]]] = {}
    for f in report.findings:
        findings_by_artifact.setdefault(f.artifact_path, []).append(f.to_dict())

    nodes_map: dict[tuple[str, str], dict[str, Any]] = {}
    for n in graph.nodes:
        if n.node_type == "ContractField":
            continue  # Keep graph readable at architectural entity level
        key = (n.node_type, n.name)
        art_findings = findings_by_artifact.get(n.artifact_path, [])
        has_err = any(
            f["severity"] == Severity.ERROR.value and (n.name in f["message"] or f["line"] == n.line)
            for f in art_findings
        )
        has_warn = any(
            f["severity"] == Severity.WARNING.value and (n.name in f["message"] or f["line"] == n.line)
            for f in art_findings
        )
        status = "error" if has_err else ("warning" if has_warn else "ok")
        if key not in nodes_map:
            nodes_map[key] = {
                "id": f"{n.node_type}:{n.name}",
                "type": n.node_type,
                "name": n.name,
                "status": status,
                "artifacts": [f"{n.artifact_path}:{n.line}"],
            }
        else:
            loc = f"{n.artifact_path}:{n.line}"
            if loc not in nodes_map[key]["artifacts"] and len(nodes_map[key]["artifacts"]) < 8:
                nodes_map[key]["artifacts"].append(loc)
            if status == "error":
                nodes_map[key]["status"] = "error"
            elif status == "warning" and nodes_map[key]["status"] == "ok":
                nodes_map[key]["status"] = "warning"

    edges_seen: set[tuple[str, str, str]] = set()
    edges_list: list[dict[str, str]] = []
    for e in graph.edges:
        ekey = (e.edge_type, e.source_name, e.target_name)
        if ekey in edges_seen:
            continue
        edges_seen.add(ekey)
        edges_list.append(
            {
                "type": e.edge_type,
                "source": e.source_name,
                "target": e.target_name,
                "artifact": f"{e.artifact_path}:{e.line}",
            }
        )

    return {
        "summary": {
            "passed": report.passed,
            "artifacts_scanned": report.artifacts_scanned,
            "nodes_extracted": report.nodes_extracted,
            "unique_nodes": len(nodes_map),
            "unique_edges": len(edges_list),
            "errors": report.error_count,
            "warnings": report.warning_count,
        },
        "nodes": list(nodes_map.values()),
        "edges": edges_list,
        "findings": [f.to_dict() for f in report.findings],
    }


def render_mermaid_flowchart(graph: SemanticArchitectureGraph) -> str:
    """Render edges as a Mermaid flowchart LR snippet."""
    lines = ["flowchart LR"]
    seen: set[tuple[str, str, str]] = set()
    for e in graph.edges[:150]:
        key = (e.source_name, e.edge_type, e.target_name)
        if key in seen:
            continue
        seen.add(key)
        s_id = re.sub(r"[^A-Za-z0-9_]", "_", e.source_name)
        t_id = re.sub(r"[^A-Za-z0-9_]", "_", e.target_name)
        lines.append(f'  {s_id}["{e.source_name}"] -->|{e.edge_type}| {t_id}["{e.target_name}"]')
    return "\n".join(lines) + "\n"


def render_graph_html(graph: SemanticArchitectureGraph, report: CheckReport) -> str:
    """Render a self-contained interactive HTML architecture & drift explorer."""
    payload_json = json.dumps(build_graph_payload(graph, report), ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>SpecMesh — Architecture &amp; Drift Explorer</title>
<style>
  :root {{
    --bg: #0b1120; --panel: #111827; --border: #1f2937; --text: #e5e7eb;
    --muted: #9ca3af; --accent: #38bdf8; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }}
  header {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; padding: 14px 20px; border-bottom: 1px solid var(--border); background: var(--panel); }}
  .brand {{ font-weight: 700; font-size: 16px; letter-spacing: 0.3px; }}
  .brand span {{ color: var(--accent); }}
  .stats {{ display: flex; gap: 10px; flex-wrap: wrap; font-size: 13px; }}
  .pill {{ padding: 4px 10px; border-radius: 999px; background: #1e293b; border: 1px solid var(--border); }}
  .pill.err {{ border-color: var(--err); color: #fca5a5; }}
  .pill.warn {{ border-color: var(--warn); color: #fcd34d; }}
  .pill.ok {{ border-color: var(--ok); color: #86efac; }}
  .controls {{ display: flex; gap: 10px; flex-wrap: wrap; padding: 12px 20px; border-bottom: 1px solid var(--border); background: #0f172a; }}
  input, select {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; font-size: 13px; }}
  input {{ min-width: 260px; flex: 1; max-width: 420px; }}
  main {{ display: grid; grid-template-columns: 1.5fr 1fr; height: calc(100vh - 118px); }}
  @media (max-width: 960px) {{ main {{ grid-template-columns: 1fr; height: auto; }} }}
  .grid-pane {{ overflow-y: auto; padding: 16px 20px; display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 10px; align-content: start; }}
  .node-card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; cursor: pointer; transition: border-color .15s; }}
  .node-card:hover, .node-card.active {{ border-color: var(--accent); }}
  .node-card.error {{ border-left: 4px solid var(--err); }}
  .node-card.warning {{ border-left: 4px solid var(--warn); }}
  .node-card.ok {{ border-left: 4px solid var(--ok); }}
  .node-type {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.6px; color: var(--muted); }}
  .node-name {{ font-weight: 600; font-size: 13px; margin: 4px 0; word-break: break-word; }}
  .node-meta {{ font-size: 11px; color: var(--muted); }}
  .side-pane {{ border-left: 1px solid var(--border); overflow-y: auto; padding: 16px 20px; background: #0d1424; }}
  h3 {{ margin: 0 0 10px; font-size: 14px; color: var(--accent); }}
  .finding {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; font-size: 12px; line-height: 1.45; }}
  .finding.error {{ border-left: 3px solid var(--err); }}
  .finding.warning {{ border-left: 3px solid var(--warn); }}
  .edge-item {{ font-size: 12px; padding: 6px 8px; border-bottom: 1px solid var(--border); font-family: ui-monospace, monospace; }}
  .muted {{ color: var(--muted); font-size: 12px; }}
</style>
</head>
<body>
<header>
  <div class="brand"><span>SpecMesh</span> Architecture &amp; Drift Explorer</div>
  <div class="stats" id="stats"></div>
</header>
<div class="controls">
  <input id="search" type="search" placeholder="Filter by node name, endpoint, table, or file path..." />
  <select id="typeFilter"><option value="ALL">All Node Types</option></select>
  <select id="statusFilter">
    <option value="ALL">All Statuses</option>
    <option value="ISSUES">Errors &amp; Warnings Only</option>
    <option value="error">Errors Only</option>
    <option value="warning">Warnings Only</option>
  </select>
</div>
<main>
  <section class="grid-pane" id="nodesGrid"></section>
  <aside class="side-pane" id="detailPane"></aside>
</main>
<script>
const DATA = {payload_json};
const statsEl = document.getElementById('stats');
const s = DATA.summary;
statsEl.innerHTML = `
  <span class="pill">Artifacts: ${{s.artifacts_scanned}}</span>
  <span class="pill">Nodes: ${{s.unique_nodes}}</span>
  <span class="pill">Edges: ${{s.unique_edges}}</span>
  <span class="pill ${{s.errors > 0 ? 'err' : 'ok'}}">Errors: ${{s.errors}}</span>
  <span class="pill ${{s.warnings > 0 ? 'warn' : 'ok'}}">Warnings: ${{s.warnings}}</span>
`;

const typeSelect = document.getElementById('typeFilter');
[...new Set(DATA.nodes.map(n => n.type))].sort().forEach(t => {{
  const opt = document.createElement('option');
  opt.value = t; opt.textContent = t;
  typeSelect.appendChild(opt);
}});

const searchEl = document.getElementById('search');
const statusSelect = document.getElementById('statusFilter');
const gridEl = document.getElementById('nodesGrid');
const detailEl = document.getElementById('detailPane');
let selectedId = null;

function renderDetail(node) {{
  if (!node) {{
    const topFindings = DATA.findings.slice(0, 40);
    detailEl.innerHTML = `<h3>All Coherence Findings (${{DATA.findings.length}})</h3>` + (
      topFindings.length === 0
        ? '<p class="muted">No cross-artifact drift detected. Ready for Refinement!</p>'
        : topFindings.map(f => `
          <div class="finding ${{f.severity}}">
            <div><b>[${{f.severity.toUpperCase()}}][${{f.rule_id}}]</b> ${{f.artifact_path}}:${{f.line}}</div>
            <div style="margin-top:4px">${{f.message}}</div>
            ${{f.refinement_question ? `<div class="muted" style="margin-top:6px"><b>${{f.refinement_role}}:</b> ${{f.refinement_question}}</div>` : ''}}
          </div>
        `).join('')
    );
    return;
  }}
  const relEdges = DATA.edges.filter(e => e.source === node.name || e.target === node.name);
  const relFindings = DATA.findings.filter(f => f.message.includes(node.name) || node.artifacts.some(a => a.startsWith(f.artifact_path + ':')));
  detailEl.innerHTML = `
    <h3>${{node.type}}: ${{node.name}}</h3>
    <div class="muted" style="margin-bottom:10px">Locations:<br/>${{node.artifacts.join('<br/>')}}</div>
    <h3>Related Findings (${{relFindings.length}})</h3>
    ${{relFindings.map(f => `<div class="finding ${{f.severity}}"><b>[${{f.rule_id}}]</b> ${{f.message}}</div>`).join('') || '<p class="muted">No findings on this node.</p>'}}
    <h3 style="margin-top:14px">Connected Edges (${{relEdges.length}})</h3>
    ${{relEdges.slice(0, 50).map(e => `<div class="edge-item">${{e.source}} --[${{e.type}}]--> ${{e.target}}</div>`).join('') || '<p class="muted">No edges.</p>'}}
  `;
}}

function renderNodes() {{
  const q = searchEl.value.trim().toLowerCase();
  const tf = typeSelect.value;
  const sf = statusSelect.value;
  const filtered = DATA.nodes.filter(n => {{
    if (tf !== 'ALL' && n.type !== tf) return false;
    if (sf === 'ISSUES' && n.status === 'ok') return false;
    if ((sf === 'error' || sf === 'warning') && n.status !== sf) return false;
    if (q && !n.name.toLowerCase().includes(q) && !n.artifacts.some(a => a.toLowerCase().includes(q))) return false;
    return true;
  }}).slice(0, 300);

  gridEl.innerHTML = filtered.map(n => `
    <div class="node-card ${{n.status}} ${{selectedId === n.id ? 'active' : ''}}" data-id="${{n.id}}">
      <div class="node-type">${{n.type}}</div>
      <div class="node-name">${{n.name}}</div>
      <div class="node-meta">${{n.artifacts[0] || ''}}</div>
    </div>
  `).join('') || '<p class="muted">No matching nodes.</p>';

  gridEl.querySelectorAll('.node-card').forEach(el => {{
    el.onclick = () => {{
      const id = el.getAttribute('data-id');
      selectedId = selectedId === id ? null : id;
      const node = DATA.nodes.find(x => x.id === selectedId) || null;
      renderNodes();
      renderDetail(node);
    }};
  }});
}}

searchEl.oninput = renderNodes;
typeSelect.onchange = renderNodes;
statusSelect.onchange = renderNodes;
renderNodes();
renderDetail(null);
</script>
</body>
</html>
"""
