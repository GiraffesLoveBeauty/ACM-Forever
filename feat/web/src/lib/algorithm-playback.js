const NODES = [
  { id: 'S', x: 72, y: 214 },
  { id: 'A', x: 220, y: 88 },
  { id: 'B', x: 220, y: 340 },
  { id: 'C', x: 410, y: 88 },
  { id: 'D', x: 410, y: 340 },
  { id: 'E', x: 600, y: 340 },
  { id: 'T', x: 760, y: 214 },
];

const EDGES = [
  { id: 'A-S', from: 'S', to: 'A', weight: 4 },
  { id: 'B-S', from: 'S', to: 'B', weight: 2 },
  { id: 'A-B', from: 'A', to: 'B', weight: 1 },
  { id: 'A-C', from: 'A', to: 'C', weight: 5 },
  { id: 'B-C', from: 'B', to: 'C', weight: 8 },
  { id: 'B-D', from: 'B', to: 'D', weight: 10 },
  { id: 'B-E', from: 'B', to: 'E', weight: 9 },
  { id: 'C-D', from: 'C', to: 'D', weight: 2 },
  { id: 'C-T', from: 'C', to: 'T', weight: 6 },
  { id: 'D-T', from: 'D', to: 'T', weight: 3 },
  { id: 'D-E', from: 'D', to: 'E', weight: 1 },
  { id: 'E-T', from: 'E', to: 'T', weight: 4 },
];

const BFS_CODE = [
  'unordered_map<string, int> dist = initializeDistances(nodes, INF);',
  'unordered_map<string, string> prev;',
  'unordered_set<string> visited{start};',
  'queue<string> q; q.push(start);',
  'dist[start] = 0;',
  'while (!q.empty()) {',
  '  string u = q.front(); q.pop();',
  '  if (u == target) break;',
  '  for (const auto& [v, weight] : graph[u]) {',
  '    if (visited.count(v)) continue;',
  '    visited.insert(v);',
  '    dist[v] = dist[u] + 1;',
  '    prev[v] = u;',
  '    q.push(v);',
  '  }',
  '}',
  'return reconstructPath(prev, start, target);',
];

const DIJKSTRA_CODE = [
  'unordered_map<string, int> dist = initializeDistances(nodes, INF);',
  'unordered_map<string, string> prev;',
  'unordered_set<string> settled;',
  'dist[start] = 0;',
  'while (settled.size() < nodes.size()) {',
  '  string u = minDistanceNode(dist, settled);',
  '  if (u.empty() || dist[u] == INF) break;',
  '  settled.insert(u);',
  '  if (u == target) break;',
  '  for (const auto& [v, weight] : graph[u]) {',
  '    if (settled.count(v)) continue;',
  '    int candidate = dist[u] + weight;',
  '    if (candidate >= dist[v]) continue;',
  '    dist[v] = candidate;',
  '    prev[v] = u;',
  '  }',
  '}',
  'return reconstructPath(prev, start, target);',
];

function buildAdjacency(nodes, edges, directed) {
  const adjacency = new Map(nodes.map((node) => [node.id, []]));
  for (const edge of edges) {
    adjacency.get(edge.from)?.push({ node: edge.to, edge });
    if (!directed && edge.from !== edge.to) adjacency.get(edge.to)?.push({ node: edge.from, edge });
  }
  return adjacency;
}

function initialState(start, nodes) {
  return {
    current: null,
    edge: null,
    visited: [],
    frontier: [],
    distance: Object.fromEntries(nodes.map((node) => [node.id, Infinity])),
    previous: Object.fromEntries(nodes.map((node) => [node.id, null])),
    previousEdge: Object.fromEntries(nodes.map((node) => [node.id, null])),
    settled: [],
    path: [],
    pathEdges: [],
    done: false,
    start,
  };
}

function routeToTarget(previous, start, target) {
  const route = [];
  for (let node = target; node !== undefined && node !== null; node = previous[node]) {
    route.unshift(node);
    if (node === start) break;
  }
  return route[0] === start ? route : [];
}

function pathEdgeIds(previous, previousEdge, start, target) {
  const path = routeToTarget(previous, start, target);
  return path.slice(1).map((node) => previousEdge[node]).filter(Boolean);
}

function frontierByDistance(distance, settled, nodes) {
  const nodeOrder = new Map(nodes.map((node, index) => [node.id, index]));
  return nodes.map((node) => node.id)
    .filter((id) => !settled.includes(id) && Number.isFinite(distance[id]))
    .sort((a, b) => distance[a] - distance[b] || nodeOrder.get(a) - nodeOrder.get(b));
}

function makeFrame(state, line, message) {
  return {
    line,
    message,
    current: state.current,
    edge: state.edge,
    visited: [...state.visited],
    frontier: [...state.frontier],
    distance: { ...state.distance },
    previous: { ...state.previous },
    pathEdges: [...state.pathEdges],
    settled: [...state.settled],
    path: [...state.path],
    done: state.done,
  };
}

function makeRecorder(state) {
  const frames = [];
  return {
    frames,
    record(line, message) {
      frames.push(makeFrame(state, line, message));
    },
  };
}

export function traceBreadthFirstSearch(start, target, nodes = NODES, edges = EDGES, directed = false) {
  const nodeIds = new Set(nodes.map((node) => node.id));
  if (!nodeIds.has(start) || !nodeIds.has(target)) {
    throw new RangeError('起点和终点必须是当前图中的节点。');
  }

  const state = initialState(start, nodes);
  const recorder = makeRecorder(state);
  const adjacency = buildAdjacency(nodes, edges, directed);
  let foundTarget = false;
  recorder.record(1, '为所有节点设置初始距离，并清空前驱记录。');
  recorder.record(2, '清空每个节点的前驱记录。');

  state.visited = [start];
  recorder.record(3, `把起点 ${start} 标记为已发现。`);

  state.frontier = [start];
  recorder.record(4, `将 ${start} 放入队列。`);

  state.distance[start] = 0;
  recorder.record(5, `起点 ${start} 的边数距离设为 0。`);

  while (state.frontier.length > 0) {
    recorder.record(6, `队列非空，继续搜索。`);

    const current = state.frontier.shift();
    state.current = current;
    state.edge = null;
    state.settled.push(current);
    recorder.record(7, `取出 ${current}，它的距离为 ${state.distance[current]} 条边。`);

    if (current === target) {
      state.path = routeToTarget(state.previous, start, target);
      foundTarget = true;
      recorder.record(8, `到达终点 ${target}，跳出搜索循环。`);
      break;
    }
    recorder.record(8, `${current} 不是终点，继续检查邻居。`);

    for (const { node: neighbor, edge } of adjacency.get(current) ?? []) {
      state.edge = edge.id;
      recorder.record(9, `沿边 ${current}—${neighbor} 检查邻居 ${neighbor}。`);

      const alreadyVisited = state.visited.includes(neighbor);
      recorder.record(
        10,
        alreadyVisited
          ? `${neighbor} 已发现，跳过这条边。`
          : `${neighbor} 尚未发现，将它加入搜索队列。`,
      );
      if (alreadyVisited) continue;

      state.visited.push(neighbor);
      recorder.record(11, `将 ${neighbor} 标记为已发现。`);

      state.distance[neighbor] = state.distance[current] + 1;
      recorder.record(12, `发现 ${neighbor}，距离更新为 ${state.distance[neighbor]} 条边。`);

      state.previous[neighbor] = current;
      state.previousEdge[neighbor] = edge.id;
      recorder.record(13, `记录 ${neighbor} 的前驱为 ${current}。`);

      state.frontier.push(neighbor);
      recorder.record(14, `将 ${neighbor} 放入队尾。`);
    }
    recorder.record(15, `检查完 ${current} 的所有邻居。`);
  }

  if (!foundTarget) {
    state.current = null;
    state.edge = null;
    recorder.record(6, '队列为空，循环条件不再成立。');
  }

  state.path = routeToTarget(state.previous, start, target);
  state.pathEdges = pathEdgeIds(state.previous, state.previousEdge, start, target);
  recorder.record(16, '广度优先搜索循环结束。');
  state.done = true;
  recorder.record(17, state.path.length ? `还原从 ${start} 到 ${target} 的最少边数路径。` : `无法到达 ${target}。`);

  return recorder.frames;
}

export function traceDijkstra(start, target, nodes = NODES, edges = EDGES, directed = false) {
  const nodeIds = new Set(nodes.map((node) => node.id));
  if (!nodeIds.has(start) || !nodeIds.has(target)) {
    throw new RangeError('起点和终点必须是当前图中的节点。');
  }
  if (edges.some((edge) => !Number.isFinite(Number(edge.weight ?? 1)) || Number(edge.weight ?? 1) < 0)) {
    throw new RangeError('Dijkstra 需要每条边权为非负数的图。');
  }

  const state = initialState(start, nodes);
  const recorder = makeRecorder(state);
  const adjacency = buildAdjacency(nodes, edges, directed);
  recorder.record(1, '为所有节点设置初始距离，并清空前驱记录。');
  recorder.record(2, '清空每个节点的前驱记录。');
  recorder.record(3, '初始化已确定最短距离的节点集合。');

  state.distance[start] = 0;
  recorder.record(4, `起点 ${start} 的距离设为 0。`);

  while (true) {
    state.frontier = frontierByDistance(state.distance, state.settled, nodes);
    recorder.record(5, '已确定节点少于总节点数，继续搜索。');

    const current = state.frontier[0];
    if (current === undefined) {
      state.current = null;
      state.edge = null;
      recorder.record(6, '没有可选的未处理节点。');
      recorder.record(7, '没有可达节点，跳出搜索循环。');
      break;
    }

    state.current = current;
    state.edge = null;
    recorder.record(6, `选中当前距离最小的节点 ${current}。`);
    recorder.record(7, `${current} 仍可达，继续处理。`);

    state.frontier = state.frontier.filter((id) => id !== current);

    state.settled.push(current);
    state.visited = [...state.settled];
    recorder.record(8, `距离已确定，${current} 加入 settled 集合。`);

    if (current === target) {
      state.path = routeToTarget(state.previous, start, target);
      recorder.record(9, `到达终点 ${target}，跳出搜索循环。`);
      break;
    }
    recorder.record(9, `${current} 不是终点，检查相邻边。`);

    for (const { node: neighbor, edge } of adjacency.get(current) ?? []) {
      state.edge = edge.id;
      recorder.record(10, `沿边 ${current}—${neighbor} 检查边权 ${edge.weight}。`);

      if (state.settled.includes(neighbor)) {
        recorder.record(11, `${neighbor} 的距离已确定，跳过松弛。`);
        continue;
      }

      const candidate = state.distance[current] + Number(edge.weight ?? 1);
      recorder.record(12, `候选距离为 ${state.distance[current]} + ${edge.weight} = ${candidate}。`);

      if (candidate >= state.distance[neighbor]) {
        recorder.record(13, `候选值没有更短，保留 ${neighbor} 的距离 ${state.distance[neighbor]}。`);
        continue;
      }

      state.distance[neighbor] = candidate;
      state.previous[neighbor] = current;
      state.previousEdge[neighbor] = edge.id;
      state.frontier = frontierByDistance(state.distance, state.settled, nodes);
      recorder.record(14, `距离更新为 ${candidate}。`);
      recorder.record(15, `记录 ${neighbor} 的前驱为 ${current}。`);
    }
    recorder.record(16, `检查完 ${current} 的所有邻居。`);
  }

  recorder.record(17, '退出 Dijkstra 搜索循环。');
  if (!state.path.length) state.path = routeToTarget(state.previous, start, target);
  state.pathEdges = pathEdgeIds(state.previous, state.previousEdge, start, target);
  state.done = true;
  recorder.record(18, state.path.length ? `还原从 ${start} 到 ${target} 的最短路径。` : `无法到达 ${target}。`);

  return recorder.frames;
}

export const ALGORITHM_PLAYBACK_GRAPH = Object.freeze({ nodes: NODES, edges: EDGES });
export const DEFAULT_PLAYBACK_GRAPH = Object.freeze({
  nodes: NODES.map((node) => ({ ...node, label: node.id })),
  edges: EDGES.map((edge) => ({ ...edge })),
  directed: false,
  allowMultiEdges: true,
});
export const ALGORITHM_PLAYBACK_CODE = Object.freeze({
  bfs: BFS_CODE,
  dijkstra: DIJKSTRA_CODE,
});
