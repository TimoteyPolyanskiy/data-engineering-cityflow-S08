"""Builds docs/lab07/dbt_graph.png (and .dot) from dbt/target/manifest.json.

Usage (after `dbt docs generate`): uv run python scripts/lab07/build_graph.py
Needs Graphviz `dot`. Only sources and models are drawn; tests are left out.
"""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
manifest = json.loads((ROOT / "dbt" / "target" / "manifest.json").read_text(encoding="utf-8"))

LAYER_COLOR = {"source": "#e2e8f0", "staging": "#dbeafe", "intermediate": "#fef3c7", "marts": "#dcfce7"}


def node_info(unique_id: str) -> tuple[str, str, str]:
    """(node id, label, layer) for a source or a model."""
    if unique_id.startswith("source."):
        src = manifest["sources"][unique_id]
        return unique_id, f"{src['schema']}.{src['name']}\nsource('{src['source_name']}')", "source"
    model = manifest["nodes"][unique_id]
    layer = model["fqn"][1] if len(model["fqn"]) > 2 else "marts"
    mat = model["config"]["materialized"]
    return unique_id, f"{model['name']}\n({mat})", layer


edges, nodes = [], {}
for child, parents in manifest["parent_map"].items():
    if not child.startswith("model."):
        continue
    nodes[child] = node_info(child)
    for parent in parents:
        if parent.startswith(("model.", "source.")):
            nodes[parent] = node_info(parent)
            edges.append((parent, child))

lines = ["digraph dbt {", "  rankdir=LR; nodesep=0.25; ranksep=0.6;",
         '  node [shape=box, style="rounded,filled", fontname="Liberation Sans", fontsize=11];']
for layer in ("source", "staging", "intermediate", "marts"):
    members = sorted(n for n, (_, _, l) in nodes.items() if l == layer)
    lines.append("  { rank=same; " + " ".join(f'"{n}";' for n in members) + " }")
    for n in members:
        _, label, _ = nodes[n]
        lines.append(f'  "{n}" [label="{label}", fillcolor="{LAYER_COLOR[layer]}"];')
for parent, child in sorted(edges):
    lines.append(f'  "{parent}" -> "{child}";')
lines.append("}")

dot_path = ROOT / "docs" / "lab07" / "dbt_graph.dot"
dot_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
subprocess.run(["dot", "-Tpng", "-Gdpi=170", str(dot_path), "-o", str(dot_path.with_suffix(".png"))], check=True)
print(f"Written {dot_path.relative_to(ROOT)} and dbt_graph.png: {len(nodes)} nodes, {len(edges)} edges")
