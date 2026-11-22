/** Layered layout for a prerequisite DAG, drawn as SVG without a graph library.
 *
 * Each topic sits one layer to the right of its deepest prerequisite (longest path), so every
 * edge points left → right. Within a layer, nodes are ordered by the average row of their
 * prerequisites (one barycentre pass), which removes most crossings in small graphs. */

export interface GraphNodeIn {
  id: string;
  label: string;
  state: "locked" | "ready" | "done" | "external";
  prerequisites: string[];
}

export interface GraphNode extends GraphNodeIn {
  layer: number;
  row: number;
  x: number;
  y: number;
}

export interface GraphEdge {
  from: string;
  to: string;
  /** SVG path from the prerequisite's right edge to the dependent's left edge. */
  d: string;
}

export interface GraphLayout {
  nodes: GraphNode[];
  edges: GraphEdge[];
  width: number;
  height: number;
}

export const NODE_W = 168;
export const NODE_H = 40;
const GAP_X = 64;
const GAP_Y = 18;
const PAD = 12;

export function layoutGraph(input: GraphNodeIn[]): GraphLayout {
  const byId = new Map(input.map((n) => [n.id, n]));
  const prereqs = (id: string) => (byId.get(id)?.prerequisites ?? []).filter((p) => byId.has(p) && p !== id);

  // Longest path from a source; a cycle (shouldn't happen) is cut where it's found.
  const layer = new Map<string, number>();
  const visiting = new Set<string>();
  const depth = (id: string): number => {
    const known = layer.get(id);
    if (known !== undefined) return known;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const d = Math.max(-1, ...prereqs(id).map(depth)) + 1;
    visiting.delete(id);
    layer.set(id, d);
    return d;
  };
  input.forEach((n) => depth(n.id));

  const layers: string[][] = [];
  for (const n of input) {
    const l = layer.get(n.id)!;
    (layers[l] ??= []).push(n.id);
  }
  const row = new Map<string, number>();
  layers.forEach((ids, l) => {
    if (l > 0) {
      const bary = (id: string) => {
        const ps = prereqs(id).map((p) => row.get(p) ?? 0);
        return ps.length ? ps.reduce((a, b) => a + b, 0) / ps.length : Number.MAX_SAFE_INTEGER;
      };
      // Stable: ties keep the input order (the tree order).
      ids.sort((a, b) => bary(a) - bary(b));
    }
    ids.forEach((id, i) => row.set(id, i));
  });

  const nodes: GraphNode[] = input.map((n) => {
    const l = layer.get(n.id)!;
    const r = row.get(n.id)!;
    return { ...n, layer: l, row: r, x: PAD + l * (NODE_W + GAP_X), y: PAD + r * (NODE_H + GAP_Y) };
  });
  const pos = new Map(nodes.map((n) => [n.id, n]));
  const edges: GraphEdge[] = [];
  for (const n of nodes) {
    for (const p of prereqs(n.id)) {
      const a = pos.get(p)!;
      const x1 = a.x + NODE_W;
      const y1 = a.y + NODE_H / 2;
      const x2 = n.x;
      const y2 = n.y + NODE_H / 2;
      const mid = (x1 + x2) / 2;
      edges.push({ from: p, to: n.id, d: `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}` });
    }
  }
  const width = PAD * 2 + Math.max(1, layers.length) * NODE_W + Math.max(0, layers.length - 1) * GAP_X;
  const tallest = Math.max(1, ...layers.map((ids) => ids.length));
  const height = PAD * 2 + tallest * NODE_H + (tallest - 1) * GAP_Y;
  return { nodes, edges, width, height };
}
