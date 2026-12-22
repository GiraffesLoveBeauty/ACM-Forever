import test from 'node:test';
import assert from 'node:assert/strict';
import {
  GRAPH_VIEWBOX,
  analyzeGraph,
  layoutGraph,
  parseGraphInput,
  serializeGraphInput,
} from '../src/lib/graph-editor.js';
import {
  traceBreadthFirstSearch,
  traceDijkstra,
} from '../src/lib/algorithm-playback.js';

test('edge lists preserve isolated vertices and round-trip weights', () => {
  const graph = parseGraphInput('edge_list', 'node A\nnode B\nnode C\nA B 2.5\nB B 0', {
    directed: false,
    allowMultiEdges: true,
  });

  assert.deepEqual(graph.nodes.map((node) => node.id), ['A', 'B', 'C']);
  assert.equal(graph.edges.length, 2);
  const restored = parseGraphInput('edge_list', serializeGraphInput('edge_list', graph), {
    directed: false,
    allowMultiEdges: true,
  });
  assert.deepEqual(restored.edges.map((edge) => [edge.from, edge.to, edge.weight]), [
    ['A', 'B', 2.5],
    ['B', 'B', 0],
  ]);
});

test('all graph input formats create nodes and weighted edges', () => {
  const parent = parseGraphInput('parent_array', 'parents: _ S S\nchildren: S A B', {
    directed: false,
    allowMultiEdges: true,
  });
  const adjacency = parseGraphInput('adj_list', 'A: B(3), C(1)\nB: C(2)', {
    directed: true,
    allowMultiEdges: true,
  });
  const coordinates = parseGraphInput('coords', 'A 10 20\nB 80 90\nedge A B 4', {
    directed: false,
    allowMultiEdges: true,
  });

  assert.deepEqual(parent.edges.map((edge) => [edge.from, edge.to]), [['S', 'A'], ['S', 'B']]);
  assert.equal(adjacency.edges.length, 3);
  assert.equal(adjacency.edges[0].weight, 3);
  assert.deepEqual(coordinates.nodes.map((node) => [node.x, node.y]), [[10, 20], [80, 90]]);
  assert.equal(coordinates.edges[0].weight, 4);
});

test('point sets accept indexed or automatic labels and scale coordinates into the canvas', () => {
  const indexed = parseGraphInput('point_set', '1 3.45 3.53\n2 5.0 7.2\n3 2.75 3.8');
  const automatic = parseGraphInput('point_set', '3.45 3.53\n5.0 7.2', { oneIndexed: false });

  assert.deepEqual(indexed.nodes.map((node) => node.id), ['1', '2', '3']);
  assert.deepEqual(automatic.nodes.map((node) => node.id), ['0', '1']);
  assert.equal(indexed.edges.length, 0);
  assert.ok(indexed.nodes.every((node) => node.x >= 56 && node.x <= GRAPH_VIEWBOX.width - 56));
  assert.ok(indexed.nodes.every((node) => node.y >= 55.9 && node.y <= GRAPH_VIEWBOX.height - 55.9));
  const restored = parseGraphInput('point_set', serializeGraphInput('point_set', indexed));
  assert.deepEqual(restored.nodes.map((node) => node.id), ['1', '2', '3']);
  assert.throws(() => parseGraphInput('point_set', '1 2 3\n1 4 5'), /编号 1 重复/);
});

test('layouts place every node within the canvas', () => {
  const nodes = ['A', 'B', 'C', 'D'].map((id) => ({ id, label: id, x: null, y: null }));
  const edges = [
    { id: 'ab', from: 'A', to: 'B', weight: 1 },
    { id: 'ac', from: 'A', to: 'C', weight: 1 },
    { id: 'cd', from: 'C', to: 'D', weight: 1 },
  ];

  for (const layout of ['force', 'circle', 'tree', 'bipartite']) {
    const placed = layoutGraph(layout, nodes, edges);
    assert.equal(placed.length, nodes.length);
    assert.ok(placed.every((node) => node.x >= 0 && node.x <= GRAPH_VIEWBOX.width));
    assert.ok(placed.every((node) => node.y >= 0 && node.y <= GRAPH_VIEWBOX.height));
  }
});

test('analysis overlays return components, MST, bridge, bipartite and hull details', () => {
  const nodes = [
    { id: 'A', label: 'A', x: 10, y: 10 },
    { id: 'B', label: 'B', x: 90, y: 10 },
    { id: 'C', label: 'C', x: 50, y: 80 },
  ];
  const edges = [
    { id: 'ab', from: 'A', to: 'B', weight: 2 },
    { id: 'bc', from: 'B', to: 'C', weight: 3 },
    { id: 'ac', from: 'A', to: 'C', weight: 8 },
  ];

  assert.match(analyzeGraph('components', nodes, edges).summary, /连通分量 1 个/);
  assert.deepEqual(analyzeGraph('mst', nodes, edges).edges, ['ab', 'bc']);
  assert.match(analyzeGraph('bipartite', nodes, edges).summary, /不是二分图/);
  assert.deepEqual(analyzeGraph('hull', nodes, edges).hull, ['A', 'B', 'C']);
  assert.deepEqual(analyzeGraph('bridges', nodes, edges).edges, []);
});

test('playback follows the currently imported directed weighted graph', () => {
  const graph = parseGraphInput('edge_list', 'A B 9\nA C 1\nC B 2', {
    directed: true,
    allowMultiEdges: true,
  });

  const bfs = traceBreadthFirstSearch('A', 'B', graph.nodes, graph.edges, graph.directed).at(-1);
  const dijkstra = traceDijkstra('A', 'B', graph.nodes, graph.edges, graph.directed).at(-1);

  assert.deepEqual(bfs.path, ['A', 'B']);
  assert.equal(bfs.distance.B, 1);
  assert.deepEqual(dijkstra.path, ['A', 'C', 'B']);
  assert.equal(dijkstra.distance.B, 3);
});

test('Dijkstra rejects graphs with negative edge weights', () => {
  const graph = parseGraphInput('edge_list', 'A B -1', { directed: true, allowMultiEdges: true });
  assert.throws(() => traceDijkstra('A', 'B', graph.nodes, graph.edges, graph.directed), RangeError);
});

test('undirected adjacency round trips preserve parallel edges, loops and isolated nodes', () => {
  const options = { directed: false, allowMultiEdges: true };
  const graph = parseGraphInput('edge_list', 'node C\nA B 3\nA B 5\nA B 5\nB B 0', options);
  let result = graph;
  for (let i = 0; i < 2; i++) {
    result = parseGraphInput('adj_list', serializeGraphInput('adj_list', result), options);
    assert.deepEqual(result.edges, graph.edges);
    assert.deepEqual(result.nodes.map((node) => node.id).sort(), ['A', 'B', 'C']);
  }
});
