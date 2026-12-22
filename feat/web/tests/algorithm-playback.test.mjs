import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ALGORITHM_PLAYBACK_CODE,
  ALGORITHM_PLAYBACK_GRAPH,
  traceBreadthFirstSearch,
  traceDijkstra,
} from '../src/lib/algorithm-playback.js';

test('BFS records each queue and discovery update and returns the fewest-edge path', () => {
  const frames = traceBreadthFirstSearch('S', 'T');
  const result = frames.at(-1);

  assert.deepEqual(result.path, ['S', 'A', 'C', 'T']);
  assert.equal(result.distance.T, 3);
  assert.equal(result.done, true);
  assert.ok(frames.some((frame) => frame.line === 14 && frame.frontier.includes('B')));
  assert.ok(frames.some((frame) => frame.line === 11 && frame.visited.includes('C')));
  assert.ok(frames.every((frame) => frame.line >= 1 && frame.line <= ALGORITHM_PLAYBACK_CODE.bfs.length));
});

test('Dijkstra records edge relaxation and returns the minimum-weight path', () => {
  const frames = traceDijkstra('S', 'T');
  const result = frames.at(-1);
  const edgeById = new Map(ALGORITHM_PLAYBACK_GRAPH.edges.map((edge) => [edge.id, edge]));
  const weight = result.path.slice(1).reduce((sum, node, index) => {
    const key = [result.path[index], node].sort().join('-');
    return sum + edgeById.get(key).weight;
  }, 0);

  assert.deepEqual(result.path, ['S', 'B', 'A', 'C', 'D', 'T']);
  assert.equal(result.distance.T, 13);
  assert.equal(weight, 13);
  assert.equal(result.done, true);
  assert.ok(frames.some((frame) => frame.line === 12 && frame.edge !== null));
  assert.ok(frames.some((frame) => frame.line === 15 && frame.previous.C === 'A'));
  assert.ok(frames.every((frame) => frame.line >= 1 && frame.line <= ALGORITHM_PLAYBACK_CODE.dijkstra.length));
});

test('the selected node can be the destination', () => {
  const frames = traceDijkstra('C', 'C');

  assert.deepEqual(frames.at(-1).path, ['C']);
  assert.equal(frames.at(-1).distance.C, 0);
});

test('frames keep their own snapshot as later steps update distances', () => {
  const frames = traceBreadthFirstSearch('S', 'T');
  const initial = frames[0];

  assert.equal(initial.distance.A, Infinity);
  assert.equal(initial.previous.A, null);
  assert.deepEqual(initial.frontier, []);
  assert.notEqual(initial.distance, frames[1].distance);
});

test('unknown graph nodes are rejected', () => {
  assert.throws(() => traceBreadthFirstSearch('?', 'T'), RangeError);
  assert.throws(() => traceDijkstra('S', '?'), RangeError);
});

test('the synchronized examples use C++ containers and keep valid highlighted lines', () => {
  assert.ok(ALGORITHM_PLAYBACK_CODE.bfs[0].includes('unordered_map<string, int>'));
  assert.ok(ALGORITHM_PLAYBACK_CODE.bfs.some((line) => line.includes('queue<string>')));
  assert.ok(ALGORITHM_PLAYBACK_CODE.dijkstra.some((line) => line.includes('settled.insert(u)')));

  for (const algorithm of ['bfs', 'dijkstra']) {
    const frames = algorithm === 'bfs' ? traceBreadthFirstSearch('S', 'T') : traceDijkstra('S', 'T');
    assert.ok(frames.every((frame) => frame.line >= 1 && frame.line <= ALGORITHM_PLAYBACK_CODE[algorithm].length));
  }
});
