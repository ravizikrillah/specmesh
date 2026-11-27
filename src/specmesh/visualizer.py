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
            continue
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
    """Render a self-contained interactive HTML architecture, SVG topology & FSM explorer."""
    payload_json = json.dumps(build_graph_payload(graph, report), ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>SpecMesh — Architecture, Topology &amp; FSM Explorer</title>
<style>
  :root {{
    --bg: #0b1120; --panel: #111827; --border: #1f2937; --text: #e5e7eb;
    --muted: #9ca3af; --accent: #38bdf8; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }}
  header {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; padding: 12px 20px; border-bottom: 1px solid var(--border); background: var(--panel); }}
  .brand {{ font-weight: 700; font-size: 16px; }}
  .brand span {{ color: var(--accent); }}
  .stats {{ display: flex; gap: 8px; flex-wrap: wrap; font-size: 12px; }}
  .pill {{ padding: 4px 10px; border-radius: 999px; background: #1e293b; border: 1px solid var(--border); }}
  .pill.err {{ border-color: var(--err); color: #fca5a5; }}
  .pill.warn {{ border-color: var(--warn); color: #fcd34d; }}
  .pill.ok {{ border-color: var(--ok); color: #86efac; }}
  .controls {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; padding: 10px 20px; border-bottom: 1px solid var(--border); background: #0f172a; }}
  .tabs {{ display: flex; gap: 6px; margin-right: 8px; }}
  .tab-btn {{ background: var(--panel); color: var(--muted); border: 1px solid var(--border); border-radius: 8px; padding: 7px 12px; font-size: 12px; font-weight: 600; cursor: pointer; }}
  .tab-btn.active {{ color: var(--bg); background: var(--accent); border-color: var(--accent); }}
  input, select {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 7px 10px; font-size: 12px; }}
  input {{ min-width: 220px; flex: 1; max-width: 360px; }}
  main {{ display: grid; grid-template-columns: 1.6fr 1fr; height: calc(100vh - 112px); }}
  @media (max-width: 960px) {{ main {{ grid-template-columns: 1fr; height: auto; }} }}
  .view-pane {{ position: relative; overflow: hidden; display: flex; flex-direction: column; }}
  .grid-pane {{ overflow-y: auto; padding: 16px 20px; display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; align-content: start; height: 100%; }}
  .svg-wrap {{ width: 100%; height: 100%; background: radial-gradient(circle at 50% 50%, #111b33 0%, #0b1120 100%); cursor: grab; }}
  .svg-wrap:active {{ cursor: grabbing; }}
  .svg-hint {{ position: absolute; bottom: 10px; left: 14px; font-size: 11px; color: var(--muted); background: rgba(17,24,39,0.85); padding: 4px 10px; border-radius: 6px; border: 1px solid var(--border); pointer-events: none; }}
  .node-card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; cursor: pointer; transition: border-color .15s; }}
  .node-card:hover, .node-card.active {{ border-color: var(--accent); }}
  .node-card.error {{ border-left: 4px solid var(--err); }}
  .node-card.warning {{ border-left: 4px solid var(--warn); }}
  .node-card.ok {{ border-left: 4px solid var(--ok); }}
  .node-type {{ font-size: 10px; text-transform: uppercase; letter-spacing: 0.6px; color: var(--muted); }}
  .node-name {{ font-weight: 600; font-size: 13px; margin: 4px 0; word-break: break-word; }}
  .node-meta {{ font-size: 11px; color: var(--muted); }}
  .side-pane {{ border-left: 1px solid var(--border); overflow-y: auto; padding: 16px 20px; background: #0d1424; }}
  h3 {{ margin: 0 0 10px; font-size: 14px; color: var(--accent); }}
  .finding {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; font-size: 12px; line-height: 1.45; }}
  .finding.error {{ border-left: 3px solid var(--err); }}
  .finding.warning {{ border-left: 3px solid var(--warn); }}
  .edge-item {{ font-size: 12px; padding: 6px 8px; border-bottom: 1px solid var(--border); font-family: ui-monospace, monospace; }}
  .muted {{ color: var(--muted); font-size: 12px; }}
  .hidden {{ display: none !important; }}
</style>
</head>
<body>
<header>
  <div class="brand"><span>SpecMesh</span> Architecture, Topology &amp; FSM Explorer</div>
  <div class="stats" id="stats"></div>
</header>
<div class="controls">
  <div class="tabs">
    <button class="tab-btn active" data-tab="topology">Visual Topology</button>
    <button class="tab-btn" data-tab="fsm">FSM View</button>
    <button class="tab-btn" data-tab="cards">Cards Grid</button>
  </div>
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
  <section class="view-pane">
    <div id="topologyView" class="svg-wrap">
      <svg id="topoSvg" width="100%" height="100%"></svg>
      <div class="svg-hint">Drag nodes to rearrange · Scroll to zoom · Drag background to pan · Click node for details</div>
    </div>
    <div id="fsmView" class="svg-wrap hidden">
      <svg id="fsmSvg" width="100%" height="100%"></svg>
      <div class="svg-hint">FSM View: Cyan = Initial · Green = Terminal · Red = Dead-End / Drift · Slate = Intermediate</div>
    </div>
    <div id="cardsView" class="grid-pane hidden"></div>
  </section>
  <aside class="side-pane" id="detailPane"></aside>
</main>
<script>
const DATA = {payload_json};
const escHtml = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const s = DATA.summary;
document.getElementById('stats').innerHTML = `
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
const detailEl = document.getElementById('detailPane');
let activeTab = 'topology';
let selectedId = null;

function getFilteredNodes() {{
  const q = searchEl.value.trim().toLowerCase();
  const tf = typeSelect.value;
  const sf = statusSelect.value;
  return DATA.nodes.filter(n => {{
    if (tf !== 'ALL' && n.type !== tf) return false;
    if (sf === 'ISSUES' && n.status === 'ok') return false;
    if ((sf === 'error' || sf === 'warning') && n.status !== sf) return false;
    if (q && !n.name.toLowerCase().includes(q) && !n.artifacts.some(a => a.toLowerCase().includes(q))) return false;
    return true;
  }});
}}

function renderDetail(node) {{
  if (!node) {{
    const topFindings = DATA.findings.slice(0, 50);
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

function renderInteractiveSvg(svgEl, nodes, edges, colorFn) {{
  const rect = svgEl.getBoundingClientRect();
  const W = rect.width || 800, H = rect.height || 560;
  let panX = 0, panY = 0, scale = 1;

  // Group nodes in a clean layered/radial layout
  const pos = {{}};
  const cols = Math.max(3, Math.ceil(Math.sqrt(nodes.length)));
  nodes.forEach((n, idx) => {{
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    pos[n.name] = {{
      x: 90 + col * 190 + (row % 2) * 45,
      y: 70 + row * 95,
    }};
  }});

  svgEl.innerHTML = `
    <defs>
      <marker id="arrow-${{svgEl.id}}" viewBox="0 0 10 10" refX="20" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />
      </marker>
    </defs>
    <g id="vp-${{svgEl.id}}"></g>
  `;
  const vp = svgEl.querySelector(`#vp-${{svgEl.id}}`);

  function draw() {{
    vp.setAttribute('transform', `translate(${{panX}},${{panY}}) scale(${{scale}})`);
    const edgeHtml = edges.map(e => {{
      const p1 = pos[e.source], p2 = pos[e.target];
      if (!p1 || !p2) return '';
      return `<line x1="${{p1.x}}" y1="${{p1.y}}" x2="${{p2.x}}" y2="${{p2.y}}" stroke="#334155" stroke-width="1.4" marker-end="url(#arrow-${{svgEl.id}})"><title>${{escHtml(e.source)}} --[${{escHtml(e.type)}}]--> ${{escHtml(e.target)}}</title></line>`;
    }}).join('');

    const nodeHtml = nodes.map(n => {{
      const p = pos[n.name];
      const stroke = colorFn(n);
      const label = n.name.length > 22 ? n.name.slice(0, 20) + '…' : n.name;
      const sel = selectedId === n.id ? 'stroke-width="3"' : 'stroke-width="1.8"';
      return `
        <g class="svg-node" data-id="${{escHtml(n.id)}}" data-name="${{escHtml(n.name)}}" transform="translate(${{p.x}},${{p.y}})" style="cursor:pointer">
          <rect x="-78" y="-20" width="156" height="40" rx="8" fill="#111827" stroke="${{stroke}}" ${{sel}} />
          <text x="0" y="-4" text-anchor="middle" fill="#9ca3af" font-size="9">${{escHtml(n.type)}}</text>
          <text x="0" y="11" text-anchor="middle" fill="#e5e7eb" font-size="11" font-weight="600">${{escHtml(label)}}</text>
          <title>${{escHtml(n.type)}}: ${{escHtml(n.name)}}</title>
        </g>
      `;
    }}).join('');
    vp.innerHTML = edgeHtml + nodeHtml;

    vp.querySelectorAll('.svg-node').forEach(g => {{
      g.onmousedown = (ev) => {{
        ev.stopPropagation();
        const name = g.getAttribute('data-name');
        const id = g.getAttribute('data-id');
        const startX = ev.clientX, startY = ev.clientY;
        const orig = {{...pos[name]}};
        let moved = false;
        const onMove = (mev) => {{
          const dx = (mev.clientX - startX) / scale;
          const dy = (mev.clientY - startY) / scale;
          if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;
          pos[name].x = orig.x + dx;
          pos[name].y = orig.y + dy;
          draw();
        }};
        const onUp = () => {{
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
          if (!moved) {{
            selectedId = selectedId === id ? null : id;
            renderDetail(DATA.nodes.find(x => x.id === selectedId) || null);
            draw();
          }}
        }};
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      }};
    }});
  }}

  svgEl.onwheel = (ev) => {{
    ev.preventDefault();
    scale = Math.min(2.5, Math.max(0.25, scale * (ev.deltaY < 0 ? 1.1 : 0.9)));
    draw();
  }};
  svgEl.onmousedown = (ev) => {{
    const sx = ev.clientX - panX, sy = ev.clientY - panY;
    const onMove = (mev) => {{ panX = mev.clientX - sx; panY = mev.clientY - sy; draw(); }};
    const onUp = () => {{ window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp); }};
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  }};

  draw();
}}

function renderActiveView() {{
  const filtered = getFilteredNodes();
  if (activeTab === 'cards') {{
    const grid = document.getElementById('cardsView');
    grid.innerHTML = filtered.slice(0, 300).map(n => `
      <div class="node-card ${{n.status}} ${{selectedId === n.id ? 'active' : ''}}" data-id="${{n.id}}">
        <div class="node-type">${{n.type}}</div>
        <div class="node-name">${{n.name}}</div>
        <div class="node-meta">${{n.artifacts[0] || ''}}</div>
      </div>
    `).join('') || '<p class="muted">No matching nodes.</p>';
    grid.querySelectorAll('.node-card').forEach(el => {{
      el.onclick = () => {{
        const id = el.getAttribute('data-id');
        selectedId = selectedId === id ? null : id;
        renderActiveView();
        renderDetail(DATA.nodes.find(x => x.id === selectedId) || null);
      }};
    }});
  }} else if (activeTab === 'topology') {{
    const subset = filtered.slice(0, 90);
    const names = new Set(subset.map(n => n.name));
    const edges = DATA.edges.filter(e => names.has(e.source) && names.has(e.target));
    renderInteractiveSvg(
      document.getElementById('topoSvg'),
      subset,
      edges,
      n => n.status === 'error' ? '#ef4444' : (n.status === 'warning' ? '#f59e0b' : '#22c55e')
    );
  }} else if (activeTab === 'fsm') {{
    const fsmNodes = filtered.filter(n => n.type === 'State');
    const fsmEdges = DATA.edges.filter(e => e.type === 'TRANSITIONS_TO');
    const initials = new Set(['NEW', 'INIT', 'INITIAL', 'CREATED', 'DRAFT', 'START', 'OPEN']);
    const terminals = new Set(['COMPLETED', 'CANCELLED', 'CANCELED', 'FAILED', 'REJECTED', 'EXPIRED', 'CLOSED', 'DONE']);
    renderInteractiveSvg(
      document.getElementById('fsmSvg'),
      fsmNodes,
      fsmEdges,
      n => n.status === 'error' ? '#ef4444' : (initials.has(n.name) ? '#38bdf8' : (terminals.has(n.name) ? '#22c55e' : '#64748b'))
    );
  }}
}}

document.querySelectorAll('.tab-btn').forEach(btn => {{
  btn.onclick = () => {{
    activeTab = btn.getAttribute('data-tab');
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b === btn));
    document.getElementById('topologyView').classList.toggle('hidden', activeTab !== 'topology');
    document.getElementById('fsmView').classList.toggle('hidden', activeTab !== 'fsm');
    document.getElementById('cardsView').classList.toggle('hidden', activeTab !== 'cards');
    renderActiveView();
  }};
}});

searchEl.oninput = renderActiveView;
typeSelect.onchange = renderActiveView;
statusSelect.onchange = renderActiveView;
renderActiveView();
renderDetail(null);
</script>
</body>
</html>
"""
