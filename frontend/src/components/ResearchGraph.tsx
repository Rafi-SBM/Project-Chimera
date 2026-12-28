"use client";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Minus,
  Plus,
  RotateCcw,
  Loader2,
  Network,
} from "lucide-react";
import { API_URL } from "../types/research";
interface GraphNode {
  id: string;
  name: string;
  type: string;
  url?: string;
}
interface GraphLink {
  source: string;
  target: string;
  relation: string;
}
const nodeColor = (type: string) =>
  type === "publication"
    ? "#234f87"
    : ["organism", "subject", "stressor"].includes(type)
      ? "#39776d"
      : ["gene", "pathway", "chemical"].includes(type)
        ? "#806493"
        : "#82909e";
function layout(nodes: GraphNode[], links: GraphLink[]) {
  const points = nodes.map((node, index) => {
    const angle = index * 2.399963;
    const radius = 60 + Math.sqrt(index / Math.max(nodes.length, 1)) * 210;
    return {
      id: node.id,
      x: 440 + Math.cos(angle) * radius,
      y: 290 + Math.sin(angle) * radius,
    };
  });
  const byId = new Map(points.map((point) => [point.id, point]));
  for (let iteration = 0; iteration < 140; iteration++) {
    const forces = points.map(() => ({ x: 0, y: 0 }));
    for (let a = 0; a < points.length; a++)
      for (let b = a + 1; b < points.length; b++) {
        const dx = points[a].x - points[b].x,
          dy = points[a].y - points[b].y;
        const distance = Math.max(12, Math.hypot(dx, dy));
        const strength = 1000 / (distance * distance);
        forces[a].x += (dx / distance) * strength;
        forces[a].y += (dy / distance) * strength;
        forces[b].x -= (dx / distance) * strength;
        forces[b].y -= (dy / distance) * strength;
      }
    for (const link of links) {
      const a = byId.get(link.source),
        b = byId.get(link.target);
      if (!a || !b) continue;
      const dx = b.x - a.x,
        dy = b.y - a.y,
        distance = Math.max(1, Math.hypot(dx, dy));
      const force = (distance - 105) * 0.015;
      const ai = points.indexOf(a),
        bi = points.indexOf(b);
      forces[ai].x += (dx / distance) * force;
      forces[ai].y += (dy / distance) * force;
      forces[bi].x -= (dx / distance) * force;
      forces[bi].y -= (dy / distance) * force;
    }
    points.forEach((point, index) => {
      point.x = Math.min(
        770,
        Math.max(
          90,
          point.x +
            Math.max(-7, Math.min(7, forces[index].x)) +
            (440 - point.x) * 0.002,
        ),
      );
      point.y = Math.min(
        520,
        Math.max(
          60,
          point.y +
            Math.max(-7, Math.min(7, forces[index].y)) +
            (290 - point.y) * 0.002,
        ),
      );
    });
  }
  return byId;
}
export function ResearchGraph({ query }: { query: string }) {
  const [graph, setGraph] = useState<{
    nodes: GraphNode[];
    links: GraphLink[];
  }>({ nodes: [], links: [] });
  const [selected, setSelected] = useState("");
  const [zoom, setZoom] = useState(1);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    fetch(`${API_URL}/visualize`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
      signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok) throw new Error("Graph unavailable");
        return res.json();
      })
      .then((data) => {
        const nodes: GraphNode[] = data.nodes || [];
        const ids = new Set(nodes.map((node) => node.id));
        const seen = new Set<string>();
        const links: GraphLink[] = (data.links || []).filter(
          (link: GraphLink) => {
            const key = `${link.source}:${link.target}:${link.relation}`;
            if (!ids.has(link.source) || !ids.has(link.target) || seen.has(key))
              return false;
            seen.add(key);
            return true;
          },
        );
        setGraph({ nodes, links });
        setSelected(
          nodes.find((node) => node.type === "publication")?.id ||
            nodes[0]?.id ||
            "",
        );
        setZoom(1);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError("The evidence graph could not be loaded. Please retry.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [query, reload]);
  const positions = useMemo(() => layout(graph.nodes, graph.links), [graph]);
  const active = graph.nodes.find((node) => node.id === selected);
  const related = graph.links.filter(
    (link) => link.source === selected || link.target === selected,
  );
  const neighbors = new Set(
    related.flatMap((link) => [link.source, link.target]),
  );
  return (
    <div className="graph-workspace">
      {loading && (
        <div className="loading-state" role="status">
          <Loader2 className="animate-spin" size={22} />
          Mapping source relationships…
        </div>
      )}
      {error && (
        <div className="notice notice-error" role="alert">
          {error}
          <button
            className="text-button"
            onClick={() => setReload((value) => value + 1)}
          >
            Retry
          </button>
        </div>
      )}
      {!loading && !error && graph.nodes.length > 0 && (
        <>
          <div className="graph-toolbar">
            <label>
              Explore a node
              <select
                aria-label="Explore a graph node"
                value={selected}
                onChange={(event) => setSelected(event.target.value)}
              >
                {graph.nodes.map((node) => (
                  <option key={node.id} value={node.id}>
                    {node.type.replaceAll("_", " ")} · {node.name}
                  </option>
                ))}
              </select>
            </label>
            <span className="field-hint">
              {graph.nodes.length} nodes · {graph.links.length} relationships
            </span>
            <div className="graph-controls">
              <button
                className="icon-button"
                aria-label="Zoom out"
                disabled={zoom <= 0.7}
                onClick={() => setZoom((value) => Math.max(0.7, value - 0.2))}
              >
                <Minus size={17} />
              </button>
              <button
                className="icon-button"
                aria-label="Reset graph zoom"
                onClick={() => setZoom(1)}
              >
                <RotateCcw size={16} />
              </button>
              <button
                className="icon-button"
                aria-label="Zoom in"
                disabled={zoom >= 1.8}
                onClick={() => setZoom((value) => Math.min(1.8, value + 0.2))}
              >
                <Plus size={17} />
              </button>
            </div>
          </div>
          <div className="graph-layout">
            <div className="graph-canvas">
              <svg
                viewBox="0 0 880 580"
                aria-label="Publication and biological entity relationships"
              >
                <g
                  transform={`translate(440 290) scale(${zoom}) translate(-440 -290)`}
                >
                  {graph.links.map((link, index) => {
                    const a = positions.get(link.source),
                      b = positions.get(link.target);
                    const connected =
                      link.source === selected || link.target === selected;
                    return a && b ? (
                      <line
                        key={index}
                        x1={a.x}
                        y1={a.y}
                        x2={b.x}
                        y2={b.y}
                        stroke={connected ? "#789bc4" : "#dce2e9"}
                        strokeWidth={connected ? 1.6 : 0.8}
                      />
                    ) : null;
                  })}
                  {graph.nodes.map((node) => {
                    const point = positions.get(node.id)!;
                    const connected =
                      neighbors.has(node.id) || node.id === selected;
                    return (
                      <g
                        key={node.id}
                        role="button"
                        tabIndex={0}
                        aria-label={`${node.type}: ${node.name}`}
                        aria-pressed={selected === node.id}
                        onClick={() => setSelected(node.id)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            setSelected(node.id);
                          }
                        }}
                        className="graph-node"
                        opacity={connected ? 1 : 0.4}
                      >
                        <title>{node.name}</title>
                        {node.id === selected && (
                          <circle
                            cx={point.x}
                            cy={point.y}
                            r={16}
                            fill="none"
                            stroke={nodeColor(node.type)}
                            strokeWidth={1.5}
                          />
                        )}
                        <circle
                          cx={point.x}
                          cy={point.y}
                          r={node.type === "publication" ? 8 : 5.5}
                          fill={nodeColor(node.type)}
                          stroke="#fff"
                          strokeWidth={2}
                        />
                        {(node.id === selected ||
                          (connected && related.length < 10)) && (
                          <text
                            x={point.x + 14}
                            y={point.y + 4}
                            fill="#26394c"
                            fontSize={12}
                            paintOrder="stroke"
                            stroke="#f8fafc"
                            strokeWidth={4}
                          >
                            {node.name.slice(0, 28)}
                            {node.name.length > 28 ? "…" : ""}
                          </text>
                        )}
                      </g>
                    );
                  })}
                </g>
              </svg>
              <div className="graph-legend">
                {[
                  ["#234f87", "Publications"],
                  ["#39776d", "Organisms & stressors"],
                  ["#806493", "Genes & pathways"],
                  ["#82909e", "Other entities"],
                ].map(([color, label]) => (
                  <span key={label}>
                    <i style={{ background: color }} />
                    {label}
                  </span>
                ))}
              </div>
            </div>
            {active && (
              <aside className="graph-inspector" aria-live="polite">
                <span className="eyebrow">
                  {active.type.replaceAll("_", " ")}
                </span>
                <h2>{active.name}</h2>
                {active.url && (
                  <a
                    className="text-button"
                    href={active.url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Open publication
                    <ArrowUpRight size={14} />
                  </a>
                )}
                <h3>{related.length} connected records</h3>
                <div className="relationship-list">
                  {related.map((link, index) => {
                    const other = graph.nodes.find(
                      (node) =>
                        node.id ===
                        (link.source === selected ? link.target : link.source),
                    );
                    return (
                      other && (
                        <button
                          key={index}
                          onClick={() => setSelected(other.id)}
                        >
                          <span>{link.relation.replaceAll("_", " ")}</span>
                          <strong>{other.name}</strong>
                        </button>
                      )
                    );
                  })}
                </div>
              </aside>
            )}
          </div>
        </>
      )}
      {!loading && !error && !graph.nodes.length && (
        <div className="empty-state">
          <Network size={28} />
          <h2>No matching relationships</h2>
          <p>Try a broader question about space biology.</p>
        </div>
      )}
    </div>
  );
}
