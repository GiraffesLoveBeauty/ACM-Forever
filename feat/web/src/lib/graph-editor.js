export const GRAPH_VIEWBOX = Object.freeze({ width: 832, height: 420 });

const MIN_NODE_DISTANCE = 58;
const MAX_NODE_COUNT = 120;
const MAX_EDGE_COUNT = 2000;

function edgeWeight(value) {
  const weight = value === '' || value === null || value === undefined ? 1 : Number(value);
  if (!Number.isFinite(weight)) throw new Error('边权必须是有限数字。');
  return weight;
}

function makeNode(id, x = null, y = null) {
  return { id: String(id), label: String(id), x, y };
}

export function cloneGraph(graph) {
  return {
    nodes: graph.nodes.map((node) => ({ ...node })),
    edges: graph.edges.map((edge) => ({ ...edge })),
    directed: Boolean(graph.directed),
    allowMultiEdges: Boolean(graph.allowMultiEdges),
  };
}

function edgeKey(edge, directed) {
  return directed || edge.from === edge.to ? `${edge.from}\u0000${edge.to}` : [edge.from, edge.to].sort().join('\u0000');
}

function addEdge(graph, from, to, weight, id, allowMultiEdges = graph.allowMultiEdges) {
  if (!graph.nodes.some((node) => node.id === from) || !graph.nodes.some((node) => node.id === to)) {
    throw new Error(`边 ${from}—${to} 引用了不存在的节点。`);
  }
  const edge = { id, from, to, weight: edgeWeight(weight) };
  if (!allowMultiEdges && graph.edges.some((existing) => edgeKey(existing, graph.directed) === edgeKey(edge, graph.directed))) {
    return false;
  }
  graph.edges.push(edge);
  return true;
}

function tokenizeNeighbors(text) {
  const tokens = [];
  const matcher = /([^\s,()]+)(?:\(([^)]+)\))?/g;
  for (const match of text.matchAll(matcher)) tokens.push({ id: match[1], weight: match[2] ?? 1 });
  return tokens;
}

function ensureCoordinates(nodes, format) {
  if (['coords', 'point_set'].includes(format) && nodes.every((node) => Number.isFinite(node.x) && Number.isFinite(node.y))) return nodes;
  return layoutGraph('circle', nodes, []);
}

function scalePointCoordinates(nodes, points) {
  if (nodes.length <= 1) return layoutGraph('circle', nodes, []);
  const minX = Math.min(...points.map((point) => point.x));
  const maxX = Math.max(...points.map((point) => point.x));
  const minY = Math.min(...points.map((point) => point.y));
  const maxY = Math.max(...points.map((point) => point.y));
  const rangeX = maxX - minX || 1;
  const rangeY = maxY - minY || 1;
  const scale = Math.min((GRAPH_VIEWBOX.width - 112) / rangeX, (GRAPH_VIEWBOX.height - 112) / rangeY);
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;

  return nodes.map((node, index) => ({
    ...node,
    x: GRAPH_VIEWBOX.width / 2 + (points[index].x - centerX) * scale,
    y: GRAPH_VIEWBOX.height / 2 + (points[index].y - centerY) * scale,
  }));
}

export function parseGraphInput(format, source, options = {}) {
  const directed = Boolean(options.directed);
  const allowMultiEdges = Boolean(options.allowMultiEdges);
  const oldNodes = new Map((options.previousNodes ?? []).map((node) => [node.id, node]));
  const lines = String(source ?? '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith('#') && !line.startsWith('//'));
  const graph = { nodes: [], edges: [], directed, allowMultiEdges };
  const nodeIds = new Set();

  function ensure(id, x = null, y = null) {
    const key = String(id).trim();
    if (!key) throw new Error('节点编号不能为空。');
    if (nodeIds.has(key)) {
      if (x !== null && y !== null) {
        const node = graph.nodes.find((item) => item.id === key);
        node.x = x;
        node.y = y;
      }
      return key;
    }
    if (graph.nodes.length >= MAX_NODE_COUNT) throw new Error(`最多支持 ${MAX_NODE_COUNT} 个节点。`);
    nodeIds.add(key);
    const old = oldNodes.get(key);
    graph.nodes.push(makeNode(key, x ?? old?.x ?? null, y ?? old?.y ?? null));
    return key;
  }

  function push(from, to, weight) {
    ensure(from);
    ensure(to);
    if (graph.edges.length >= MAX_EDGE_COUNT) throw new Error(`最多支持 ${MAX_EDGE_COUNT} 条边。`);
    addEdge(graph, String(from), String(to), weight, `edge-${graph.edges.length + 1}`);
  }

  if (format === 'edge_list') {
    let edgeLines = lines;
    if (lines.length === 1 && lines[0].startsWith('[[')) {
      const tuples = JSON.parse(lines[0]);
      if (!Array.isArray(tuples)) throw new Error('LeetCode 边表必须是二维数组。');
      for (const tuple of tuples) {
        if (!Array.isArray(tuple) || tuple.length < 2) throw new Error('每条边至少要有起点和终点。');
        push(tuple[0], tuple[1], tuple[2] ?? 1);
      }
    } else {
      if (lines.length > 1) {
        const header = lines[0].split(/[\s,]+/);
        const size = Number(header[0]);
        const edgeCount = Number(header[1]);
        if (header.length === 2 && Number.isInteger(size) && Number.isInteger(edgeCount) && size >= 0 && edgeCount === lines.length - 1) {
          const first = options.oneIndexed === false ? 0 : 1;
          for (let index = 0; index < size; index += 1) ensure(String(first + index));
          edgeLines = lines.slice(1);
        }
      }
      for (const line of edgeLines) {
        const tokens = line.split(/[\s,]+/).filter(Boolean);
        if (tokens[0]?.toLowerCase() === 'node' && tokens.length === 2) {
          ensure(tokens[1]);
          continue;
        }
        if (tokens.length < 2 || tokens.length > 3) throw new Error(`边表格式应为“起点 终点 [边权]”：${line}`);
        push(tokens[0], tokens[1], tokens[2] ?? 1);
      }
    }
  } else if (format === 'parent_array') {
    const tokenized = lines.map((line) => line.replace(/^(parents?|children|p|c)\s*[:=]\s*/i, '').replace(/[\[\]]/g, '').split(/[\s,]+/).filter(Boolean));
    if (tokenized.length === 2 && tokenized[0].length === tokenized[1].length) {
      const [parents, children] = tokenized;
      for (let index = 0; index < children.length; index += 1) {
        const parent = parents[index];
        const child = children[index];
        ensure(child);
        if (parent === '-' || parent === '_' || parent === '-1' || (options.oneIndexed !== false && parent === '0')) continue;
        push(parent, child, 1);
      }
    } else {
      const tokens = tokenized.flat();
      const first = options.oneIndexed === false ? 0 : 1;
      for (let index = 0; index < tokens.length; index += 1) ensure(String(first + index));
      for (let index = 0; index < tokens.length; index += 1) {
        const parent = tokens[index];
        if (parent === '-' || parent === '_' || parent === '-1' || (options.oneIndexed !== false && parent === '0')) continue;
        push(parent, String(first + index), 1);
      }
    }
  } else if (format === 'adj_list') {
    for (const line of lines) {
      const separator = line.indexOf(':');
      if (separator < 0) throw new Error(`邻接表格式应为“节点: 邻居(边权), ...”：${line}`);
      const from = line.slice(0, separator).trim();
      ensure(from);
      for (const item of tokenizeNeighbors(line.slice(separator + 1))) push(from, item.id, item.weight);
    }
  } else if (format === 'coords') {
    const edgeRows = [];
    for (const line of lines) {
      const tokens = line.split(/[\s,]+/).filter(Boolean);
      if (tokens[0]?.toLowerCase() === 'edge') {
        if (tokens.length < 3 || tokens.length > 4) throw new Error(`坐标图边格式应为“edge 起点 终点 [边权]”：${line}`);
        edgeRows.push(tokens.slice(1));
        continue;
      }
      if (tokens.length !== 3) throw new Error(`坐标格式应为“节点 x y”：${line}`);
      const x = Number(tokens[1]);
      const y = Number(tokens[2]);
      if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error(`节点 ${tokens[0]} 的坐标必须为数字。`);
      ensure(tokens[0], x, y);
    }
    for (const [from, to, weight = 1] of edgeRows) push(from, to, weight);
  } else if (format === 'point_set') {
    const points = [];
    const first = options.oneIndexed === false ? 0 : 1;
    for (const line of lines) {
      const tokens = line.split(/[\s,]+/).filter(Boolean);
      if (tokens.length !== 2 && tokens.length !== 3) {
        throw new Error(`点集格式应为“x y”或“编号 x y”：${line}`);
      }
      const hasId = tokens.length === 3;
      const id = hasId ? tokens[0] : String(first + points.length);
      const x = Number(tokens[hasId ? 1 : 0]);
      const y = Number(tokens[hasId ? 2 : 1]);
      if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error(`点 ${id} 的坐标必须为数字。`);
      if (points.some((point) => point.id === id)) throw new Error(`点编号 ${id} 重复。`);
      ensure(id);
      points.push({ id, x, y });
    }
    graph.nodes = scalePointCoordinates(graph.nodes, points);
  } else {
    throw new Error('请选择边表、父数组、邻接表、坐标或点集格式。');
  }

  graph.nodes = ensureCoordinates(graph.nodes, format);
  return graph;
}

export function serializeGraphInput(format, graph) {
  const nodes = graph.nodes;
  const edges = graph.edges;
  if (format === 'edge_list') {
    return [...nodes.map((node) => `node ${node.id}`), ...edges.map((edge) => `${edge.from} ${edge.to} ${edge.weight}`)].join('\n');
  }
  if (format === 'adj_list') {
    const adjacency = new Map(nodes.map((node) => [node.id, []]));
    for (const edge of edges) {
      adjacency.get(edge.from)?.push(`${edge.to}(${edge.weight})`);
      if (!graph.directed && edge.from !== edge.to) adjacency.get(edge.to)?.push(`${edge.from}(${edge.weight})`);
    }
    return [...adjacency].map(([id, neighbors]) => `${id}: ${neighbors.join(', ')}`).join('\n');
  }
  if (format === 'coords') {
    const coordinates = nodes.map((node) => `${node.id} ${node.x.toFixed(2)} ${node.y.toFixed(2)}`);
    const edgeRows = edges.map((edge) => `edge ${edge.from} ${edge.to} ${edge.weight}`);
    return [...coordinates, ...edgeRows].join('\n');
  }
  if (format === 'point_set') {
    return nodes.map((node) => `${node.id} ${node.x.toFixed(2)} ${node.y.toFixed(2)}`).join('\n');
  }
  if (format === 'parent_array') {
    const adjacency = new Map(nodes.map((node) => [node.id, []]));
    for (const edge of edges) {
      adjacency.get(edge.from)?.push(edge.to);
      if (!graph.directed && edge.from !== edge.to) adjacency.get(edge.to)?.push(edge.from);
    }
    const parent = new Map();
    for (const root of nodes) {
      if (parent.has(root.id)) continue;
      parent.set(root.id, null);
      const queue = [root.id];
      while (queue.length) {
        const current = queue.shift();
        for (const next of adjacency.get(current) ?? []) {
          if (parent.has(next)) continue;
          parent.set(next, current);
          queue.push(next);
        }
      }
    }
    return [
      `parents: ${nodes.map((node) => parent.get(node.id) ?? '_').join(' ')}`,
      `children: ${nodes.map((node) => node.id).join(' ')}`,
    ].join('\n');
  }
  throw new Error('请选择有效的图数据格式。');
}

export function layoutGraph(kind, inputNodes, inputEdges = [], directed = false, rootId = null) {
  const nodes = inputNodes.map((node) => ({ ...node }));
  const width = GRAPH_VIEWBOX.width;
  const height = GRAPH_VIEWBOX.height;
  if (nodes.length <= 1) {
    if (nodes[0]) Object.assign(nodes[0], { x: width / 2, y: height / 2 });
    return nodes;
  }
  if (kind === 'coords' && nodes.every((node) => Number.isFinite(node.x) && Number.isFinite(node.y))) return nodes;

  const adjacency = new Map(nodes.map((node) => [node.id, []]));
  for (const edge of inputEdges) {
    adjacency.get(edge.from)?.push(edge.to);
    if (!directed && edge.from !== edge.to) adjacency.get(edge.to)?.push(edge.from);
  }
  if (kind === 'circle') {
    const radius = Math.min(width * 0.39, height * 0.39);
    nodes.forEach((node, index) => {
      const angle = -Math.PI / 2 + (index / nodes.length) * Math.PI * 2;
      node.x = width / 2 + Math.cos(angle) * radius;
      node.y = height / 2 + Math.sin(angle) * radius;
    });
    return nodes;
  }

  if (kind === 'tree') {
    const levels = new Map();
    const roots = rootId && nodes.some((node) => node.id === rootId) ? [rootId] : nodes.map((node) => node.id);
    const visited = new Set();
    let componentOffset = 0;
    for (const root of roots) {
      if (visited.has(root)) continue;
      const queue = [{ id: root, depth: 0 }];
      visited.add(root);
      while (queue.length) {
        const current = queue.shift();
        const level = current.depth + componentOffset;
        if (!levels.has(level)) levels.set(level, []);
        levels.get(level).push(current.id);
        for (const next of adjacency.get(current.id) ?? []) {
          if (visited.has(next)) continue;
          visited.add(next);
          queue.push({ id: next, depth: current.depth + 1 });
        }
      }
      componentOffset = (Math.max(...levels.keys()) ?? 0) + 1;
    }
    const maxDepth = Math.max(0, ...levels.keys());
    for (const [depth, ids] of levels) {
      ids.forEach((id, index) => {
        const node = nodes.find((item) => item.id === id);
        node.x = width * ((index + 1) / (ids.length + 1));
        node.y = 42 + ((height - 84) * depth) / Math.max(1, maxDepth);
      });
    }
    return nodes;
  }

  if (kind === 'bipartite') {
    const sides = [[], []];
    const color = new Map();
    for (const node of nodes) {
      if (color.has(node.id)) continue;
      color.set(node.id, 0);
      const queue = [node.id];
      while (queue.length) {
        const current = queue.shift();
        sides[color.get(current)].push(current);
        for (const next of adjacency.get(current) ?? []) {
          if (color.has(next)) continue;
          color.set(next, 1 - color.get(current));
          queue.push(next);
        }
      }
    }
    sides.forEach((side, sideIndex) => {
      side.forEach((id, index) => {
        const node = nodes.find((item) => item.id === id);
        node.x = width * (sideIndex === 0 ? 0.28 : 0.72);
        node.y = height * ((index + 1) / (side.length + 1));
      });
    });
    return nodes;
  }

  if (kind === 'force') {
    const angle = (index) => index * 2.399963229728653;
    nodes.forEach((node, index) => {
      if (Number.isFinite(node.x) && Number.isFinite(node.y)) return;
      const radius = Math.min(width, height) * (0.2 + index / Math.max(2, nodes.length) * 0.12);
      node.x = width / 2 + Math.cos(angle(index)) * radius;
      node.y = height / 2 + Math.sin(angle(index)) * radius;
    });
    for (let iteration = 0; iteration < 90; iteration += 1) {
      const shifts = nodes.map(() => ({ x: 0, y: 0 }));
      for (let left = 0; left < nodes.length; left += 1) {
        for (let right = left + 1; right < nodes.length; right += 1) {
          const dx = nodes[left].x - nodes[right].x;
          const dy = nodes[left].y - nodes[right].y;
          const distanceSquared = Math.max(400, dx * dx + dy * dy);
          const force = 1800 / distanceSquared;
          shifts[left].x += dx * force;
          shifts[left].y += dy * force;
          shifts[right].x -= dx * force;
          shifts[right].y -= dy * force;
        }
      }
      for (const edge of inputEdges) {
        const left = nodes.findIndex((node) => node.id === edge.from);
        const right = nodes.findIndex((node) => node.id === edge.to);
        if (left < 0 || right < 0 || left === right) continue;
        const dx = nodes[right].x - nodes[left].x;
        const dy = nodes[right].y - nodes[left].y;
        const distance = Math.max(1, Math.hypot(dx, dy));
        const force = (distance - 150) * 0.0007;
        shifts[left].x += dx * force;
        shifts[left].y += dy * force;
        shifts[right].x -= dx * force;
        shifts[right].y -= dy * force;
      }
      const cooling = 1 - iteration / 120;
      nodes.forEach((node, index) => {
        node.x = Math.min(width - MIN_NODE_DISTANCE, Math.max(MIN_NODE_DISTANCE, node.x + shifts[index].x * cooling));
        node.y = Math.min(height - MIN_NODE_DISTANCE, Math.max(MIN_NODE_DISTANCE, node.y + shifts[index].y * cooling));
      });
    }
    return nodes;
  }

  return layoutGraph('circle', nodes, inputEdges, directed, rootId);
}

function componentCount(nodes, edges, directed, reverse = false) {
  const adjacency = new Map(nodes.map((node) => [node.id, []]));
  for (const edge of edges) {
    const from = reverse ? edge.to : edge.from;
    const to = reverse ? edge.from : edge.to;
    adjacency.get(from)?.push(to);
    if (!directed) adjacency.get(to)?.push(from);
  }
  const visited = new Set();
  const groups = [];
  for (const node of nodes) {
    if (visited.has(node.id)) continue;
    const group = [];
    const queue = [node.id];
    visited.add(node.id);
    while (queue.length) {
      const current = queue.shift();
      group.push(current);
      for (const next of adjacency.get(current) ?? []) {
        if (visited.has(next)) continue;
        visited.add(next);
        queue.push(next);
      }
    }
    groups.push(group);
  }
  return groups;
}

function stronglyConnectedGroups(nodes, edges) {
  const adjacency = new Map(nodes.map((node) => [node.id, []]));
  for (const edge of edges) adjacency.get(edge.from)?.push(edge.to);
  const visited = new Set();
  const order = [];
  function visit(id) {
    visited.add(id);
    for (const next of adjacency.get(id) ?? []) if (!visited.has(next)) visit(next);
    order.push(id);
  }
  for (const node of nodes) if (!visited.has(node.id)) visit(node.id);
  const groups = [];
  visited.clear();
  for (const root of order.reverse()) {
    if (visited.has(root)) continue;
    const group = [];
    const stack = [root];
    visited.add(root);
    while (stack.length) {
      const current = stack.pop();
      group.push(current);
      for (const edge of edges) {
        if (edge.to !== current || visited.has(edge.from)) continue;
        visited.add(edge.from);
        stack.push(edge.from);
      }
    }
    groups.push(group);
  }
  return groups;
}

function bipartiteGroups(nodes, edges) {
  const adjacency = new Map(nodes.map((node) => [node.id, []]));
  for (const edge of edges) {
    adjacency.get(edge.from)?.push(edge.to);
    adjacency.get(edge.to)?.push(edge.from);
  }
  const color = new Map();
  const conflict = new Set();
  for (const node of nodes) {
    if (color.has(node.id)) continue;
    color.set(node.id, 0);
    const queue = [node.id];
    while (queue.length) {
      const current = queue.shift();
      for (const next of adjacency.get(current) ?? []) {
        if (!color.has(next)) {
          color.set(next, 1 - color.get(current));
          queue.push(next);
        } else if (color.get(next) === color.get(current)) {
          conflict.add(current);
          conflict.add(next);
        }
      }
    }
  }
  return { color, conflict };
}

function minimumSpanningEdges(nodes, edges) {
  const parent = new Map(nodes.map((node) => [node.id, node.id]));
  function find(id) {
    let root = id;
    while (parent.get(root) !== root) root = parent.get(root);
    while (id !== root) {
      const next = parent.get(id);
      parent.set(id, root);
      id = next;
    }
    return root;
  }
  const result = [];
  let total = 0;
  const sorted = [...edges].sort((left, right) => Number(left.weight ?? 1) - Number(right.weight ?? 1));
  for (const edge of sorted) {
    const left = find(edge.from);
    const right = find(edge.to);
    if (left === right) continue;
    parent.set(left, right);
    result.push(edge.id);
    total += Number(edge.weight ?? 1);
  }
  return { edgeIds: result, total };
}

function convexHull(nodes) {
  const points = [...nodes].sort((left, right) => left.x - right.x || left.y - right.y);
  if (points.length < 3) return points.map((node) => node.id);
  const cross = (origin, left, right) =>
    (left.x - origin.x) * (right.y - origin.y) - (left.y - origin.y) * (right.x - origin.x);
  const lower = [];
  for (const point of points) {
    while (lower.length >= 2 && cross(lower.at(-2), lower.at(-1), point) <= 0) lower.pop();
    lower.push(point);
  }
  const upper = [];
  for (const point of [...points].reverse()) {
    while (upper.length >= 2 && cross(upper.at(-2), upper.at(-1), point) <= 0) upper.pop();
    upper.push(point);
  }
  lower.pop();
  upper.pop();
  return [...lower, ...upper].map((node) => node.id);
}

export function analyzeGraph(mode, nodes, edges, directed = false) {
  const empty = { summary: '', nodes: [], edges: [], groups: null, hull: [] };
  if (mode === 'none' || nodes.length === 0) return empty;
  if (mode === 'components') {
    const groups = directed ? stronglyConnectedGroups(nodes, edges) : componentCount(nodes, edges, false);
    return {
      ...empty,
      summary: `${directed ? '强连通分量' : '连通分量'} ${groups.length} 个`,
      groups,
      nodes: nodes.map((node) => node.id),
    };
  }
  if (mode === 'bipartite') {
    const result = bipartiteGroups(nodes, edges);
    const left = [...result.color].filter(([, color]) => color === 0).length;
    const right = result.color.size - left;
    return {
      ...empty,
      summary: result.conflict.size ? `不是二分图，冲突节点 ${result.conflict.size} 个` : `二分图，左右两侧 ${left} / ${right} 个节点`,
      nodes: result.conflict.size ? [...result.conflict] : [],
      groups: result.conflict.size
        ? null
        : [
            [...result.color].filter(([, color]) => color === 0).map(([id]) => id),
            [...result.color].filter(([, color]) => color === 1).map(([id]) => id),
          ],
    };
  }
  if (mode === 'mst') {
    if (directed) return { ...empty, summary: '最小生成树仅适用于无向图' };
    const result = minimumSpanningEdges(nodes, edges);
    return { ...empty, summary: `选中 ${result.edgeIds.length} 条边，总权重 ${result.total}`, edges: result.edgeIds };
  }
  if (mode === 'bridges') {
    if (directed) return { ...empty, summary: '桥与割点仅适用于无向图' };
    const base = componentCount(nodes, edges, false).length;
    const bridges = edges.filter((edge) => componentCount(nodes, edges.filter((item) => item.id !== edge.id), false).length > base);
    const cuts = nodes.filter((node) => {
      const remaining = nodes.filter((item) => item.id !== node.id);
      const withoutNode = edges.filter((edge) => edge.from !== node.id && edge.to !== node.id);
      return componentCount(remaining, withoutNode, false).length > base;
    });
    return { ...empty, summary: `桥 ${bridges.length} 条，割点 ${cuts.length} 个`, edges: bridges.map((edge) => edge.id), nodes: cuts.map((node) => node.id) };
  }
  if (mode === 'tree') {
    const groups = componentCount(nodes, edges, false);
    const isTree = groups.length === 1 && edges.length === nodes.length - 1 && !edges.some((edge) => edge.from === edge.to);
    return { ...empty, summary: isTree ? `树结构，${nodes.length} 个节点、${edges.length} 条边` : `森林检查：${groups.length} 个分量，${edges.length} 条边`, nodes: isTree ? nodes.map((node) => node.id) : [] };
  }
  if (mode === 'hull') {
    const hull = convexHull(nodes);
    return { ...empty, summary: `凸包包含 ${hull.length} 个节点`, nodes: hull, hull };
  }
  return empty;
}

export function createEditorNode(id, x = GRAPH_VIEWBOX.width / 2, y = GRAPH_VIEWBOX.height / 2) {
  return makeNode(id, x, y);
}
