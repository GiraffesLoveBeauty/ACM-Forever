<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import {
  ALGORITHM_PLAYBACK_CODE,
  DEFAULT_PLAYBACK_GRAPH,
  traceBreadthFirstSearch,
  traceDijkstra,
} from '../lib/algorithm-playback.js';
import {
  GRAPH_VIEWBOX,
  analyzeGraph,
  cloneGraph,
  createEditorNode,
  layoutGraph,
  parseGraphInput,
  serializeGraphInput,
} from '../lib/graph-editor.js';

const graphCases = ref([
  { id: 'case-1', name: '图例 1', history: [], graph: cloneGraph(DEFAULT_PLAYBACK_GRAPH) },
]);
const activeCaseId = ref('case-1');
const activeCase = computed(() => graphCases.value.find((item) => item.id === activeCaseId.value));
const graph = computed(() => activeCase.value?.graph ?? cloneGraph(DEFAULT_PLAYBACK_GRAPH));
const graphNodes = computed(() => graph.value.nodes);
const graphEdges = computed(() => graph.value.edges);
const nodePosition = computed(() => new Map(graphNodes.value.map((node) => [node.id, node])));
const algorithm = ref('bfs');
const start = ref(DEFAULT_PLAYBACK_GRAPH.nodes[0].id);
const target = ref(DEFAULT_PLAYBACK_GRAPH.nodes.at(-1).id);
const analysisMode = ref('none');
const playbackSpeed = ref('1');
const currentStep = ref(0);
const playing = ref(false);
const graphFormat = ref('edge_list');
const editorText = ref(serializeGraphInput(graphFormat.value, graph.value));
const pointSetExample = '1 1.0 1.0\n2 4.0 2.0\n3 2.5 4.5\n4 5.0 5.0';
const graphMessage = ref('拖动节点调整位置，切换工具添加节点或连接边。');
const toolMode = ref('select');
const selectedNodeId = ref(null);
const selectedEdgeId = ref(null);
const connectStartId = ref(null);
const zoomLevel = ref(1);
const panOffset = ref({ x: 0, y: 0 });
const oneIndexed = ref(true);
const svgRef = ref();
const undoHistory = computed(() => activeCase.value.history);
const undoLimit = 30;
let nextEdgeId = 1;
let dragSession = null;
let panSession = null;

const trace = computed(() => {
  try {
    return algorithm.value === 'bfs'
      ? traceBreadthFirstSearch(start.value, target.value, graphNodes.value, graphEdges.value, graph.value.directed)
      : traceDijkstra(start.value, target.value, graphNodes.value, graphEdges.value, graph.value.directed);
  } catch (error) {
    return [
      {
        line: 0,
        message: error.message,
        current: null,
        edge: null,
        visited: [],
        frontier: [],
        distance: Object.fromEntries(graphNodes.value.map((node) => [node.id, Infinity])),
        previous: Object.fromEntries(graphNodes.value.map((node) => [node.id, null])),
        path: [],
        pathEdges: [],
        settled: [],
        done: true,
      },
    ];
  }
});
const frame = computed(() => trace.value[currentStep.value]);
const code = computed(() => ALGORITHM_PLAYBACK_CODE[algorithm.value]);
const description = computed(() =>
  algorithm.value === 'bfs' ? '按边数逐层搜索，不使用边权' : '按累计边权更新最短距离',
);
const analysisResult = computed(() => analyzeGraph(analysisMode.value, graphNodes.value, graphEdges.value, graph.value.directed));
const selectedNode = computed(() => graphNodes.value.find((node) => node.id === selectedNodeId.value));
const selectedEdge = computed(() => graphEdges.value.find((edge) => edge.id === selectedEdgeId.value));
const invalidDijkstraWeight = computed(
  () => algorithm.value === 'dijkstra' && graphEdges.value.some((edge) => Number(edge.weight) < 0),
);
const progress = computed(() =>
  trace.value.length <= 1 ? 0 : (currentStep.value / (trace.value.length - 1)) * 100,
);
const pathText = computed(() => (frame.value.path.length ? frame.value.path.join(' → ') : '尚未找到路径'));
const pathEdges = computed(() => new Set(frame.value.pathEdges));
const analysisNodeIds = computed(() => new Set(analysisResult.value.nodes));
const analysisEdgeIds = computed(() => new Set(analysisResult.value.edges));
const analysisGroups = computed(() => new Map((analysisResult.value.groups ?? []).flatMap((group, color) => group.map((id) => [id, color]))));
const viewportTransform = computed(() => `translate(${panOffset.value.x} ${panOffset.value.y}) scale(${zoomLevel.value})`);

let timer;

function clamp(value, minimum, maximum) {
  return Math.max(minimum, Math.min(maximum, value));
}

function constrainPan(offset, zoom = zoomLevel.value) {
  if (!graphNodes.value.length) return { x: 0, y: 0 };
  const xPositions = graphNodes.value.map((node) => node.x);
  const yPositions = graphNodes.value.map((node) => node.y);
  const centerX = (Math.min(...xPositions) + Math.max(...xPositions)) / 2;
  const centerY = (Math.min(...yPositions) + Math.max(...yPositions)) / 2;
  return {
    x: clamp(offset.x, GRAPH_VIEWBOX.width * 0.1 - centerX * zoom, GRAPH_VIEWBOX.width * 0.9 - centerX * zoom),
    y: clamp(offset.y, GRAPH_VIEWBOX.height * 0.1 - centerY * zoom, GRAPH_VIEWBOX.height * 0.9 - centerY * zoom),
  };
}

function saveUndo() {
  const history = undoHistory.value;
  if (history.length >= undoLimit) history.shift();
  history.push(cloneGraph(graph.value));
}

function updateGraph(mutator, options = {}) {
  const next = cloneGraph(graph.value);
  const result = mutator(next);
  if (result === false) return false;
  activeCase.value.graph = next;
  ensureEndpoints();
  if (options.resetPlayback !== false) resetPlayback();
  return true;
}

function ensureEndpoints() {
  const ids = new Set(graphNodes.value.map((node) => node.id));
  if (!ids.has(start.value)) start.value = graphNodes.value[0]?.id ?? '';
  if (!ids.has(target.value)) target.value = graphNodes.value.at(-1)?.id ?? '';
}

function saveEditorText() {
  editorText.value = serializeGraphInput(graphFormat.value, graph.value);
}

function switchCase(id) {
  stopPlayback();
  activeCaseId.value = id;
  selectedNodeId.value = null;
  selectedEdgeId.value = null;
  connectStartId.value = null;
  ensureEndpoints();
  saveEditorText();
  resetPlayback();
}

function addCase() {
  const index = graphCases.value.length + 1;
  const id = `case-${Date.now()}-${index}`;
  const seed = {
    nodes: [createEditorNode('A')],
    edges: [],
    directed: false,
    allowMultiEdges: graph.value.allowMultiEdges,
  };
  graphCases.value.push({ id, name: `图例 ${index}`, history: [], graph: seed });
  activeCaseId.value = id;
  start.value = 'A';
  target.value = 'A';
  selectedNodeId.value = 'A';
  selectedEdgeId.value = null;
  connectStartId.value = null;
  editorText.value = serializeGraphInput(graphFormat.value, seed);
  resetPlayback();
}

function closeCase(id) {
  if (graphCases.value.length <= 1) return;
  const index = graphCases.value.findIndex((item) => item.id === id);
  graphCases.value = graphCases.value.filter((item) => item.id !== id);
  if (activeCaseId.value === id) switchCase(graphCases.value[Math.max(0, index - 1)].id);
}

function undoGraph() {
  const previous = undoHistory.value.pop();
  if (!previous) return;
  selectedNodeId.value = null;
  selectedEdgeId.value = null;
  connectStartId.value = null;
  activeCase.value.graph = previous;
  ensureEndpoints();
  saveEditorText();
  resetPlayback();
}

function nextNodeId() {
  let index = graphNodes.value.length + 1;
  while (nodePosition.value.has(`N${index}`)) index += 1;
  return `N${index}`;
}

function addNode() {
  saveUndo();
  const id = nextNodeId();
  const offset = (graphNodes.value.length % 5) * 20;
  const node = createEditorNode(id, GRAPH_VIEWBOX.width / 2 + offset, GRAPH_VIEWBOX.height / 2 + offset);
  updateGraph((next) => next.nodes.push(node));
  selectedNodeId.value = id;
  selectedEdgeId.value = null;
  graphMessage.value = `已添加节点 ${id}。`;
}

function removeNode(id = selectedNodeId.value) {
  if (!id) return;
  saveUndo();
  updateGraph((next) => {
    next.nodes = next.nodes.filter((node) => node.id !== id);
    next.edges = next.edges.filter((edge) => edge.from !== id && edge.to !== id);
  });
  selectedNodeId.value = null;
  selectedEdgeId.value = null;
  graphMessage.value = `已删除节点 ${id} 及其关联边。`;
}

function removeEdge(id = selectedEdgeId.value) {
  if (!id) return;
  saveUndo();
  updateGraph((next) => {
    next.edges = next.edges.filter((edge) => edge.id !== id);
  });
  selectedEdgeId.value = null;
  graphMessage.value = '已删除所选边。';
}

function connectNodes(from, to) {
  if (!graph.value.allowMultiEdges && graphEdges.value.some((edge) => {
    if (graph.value.directed) return edge.from === from && edge.to === to;
    return (edge.from === from && edge.to === to) || (edge.from === to && edge.to === from);
  })) {
    graphMessage.value = '这条边已存在。允许重边后可以重复添加。';
    return;
  }
  saveUndo();
  const id = `manual-edge-${nextEdgeId++}`;
  updateGraph((next) => {
    next.edges.push({ id, from, to, weight: 1 });
  });
  selectedEdgeId.value = id;
  selectedNodeId.value = null;
  graphMessage.value = from === to ? `已添加 ${from} 的自环。` : `已添加边 ${from}—${to}。`;
}

function handleNodePointerDown(event, id) {
  if (event.button !== 0) return;
  event.preventDefault();
  if (toolMode.value === 'connect') {
    if (!connectStartId.value) {
      connectStartId.value = id;
      selectedNodeId.value = id;
      graphMessage.value = `已选起点 ${id}，再点一个节点完成连边。`;
      return;
    }
    const from = connectStartId.value;
    connectStartId.value = null;
    connectNodes(from, id);
    return;
  }
  if (toolMode.value === 'delete') {
    removeNode(id);
    return;
  }
  selectedNodeId.value = id;
  selectedEdgeId.value = null;
  connectStartId.value = null;
  saveUndo();
  dragSession = { pointerId: event.pointerId, nodeId: id };
  svgRef.value?.setPointerCapture(event.pointerId);
}

function handleCanvasPointerDown(event) {
  if (event.target !== svgRef.value || toolMode.value !== 'select' || event.button !== 0) return;
  panSession = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    origin: { ...panOffset.value },
  };
  svgRef.value?.setPointerCapture(event.pointerId);
}

function handleCanvasPointerMove(event) {
  if (dragSession && event.pointerId === dragSession.pointerId) {
    const bounds = svgRef.value.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return;
    const x = ((event.clientX - bounds.left) / bounds.width) * GRAPH_VIEWBOX.width;
    const y = ((event.clientY - bounds.top) / bounds.height) * GRAPH_VIEWBOX.height;
    updateGraph((next) => {
      const node = next.nodes.find((item) => item.id === dragSession.nodeId);
      if (node) {
        const minX = Math.max(34, (34 - panOffset.value.x) / zoomLevel.value);
        const maxX = Math.min(GRAPH_VIEWBOX.width - 34, (GRAPH_VIEWBOX.width - 34 - panOffset.value.x) / zoomLevel.value);
        const minY = Math.max(34, (34 - panOffset.value.y) / zoomLevel.value);
        const maxY = Math.min(GRAPH_VIEWBOX.height - 34, (GRAPH_VIEWBOX.height - 34 - panOffset.value.y) / zoomLevel.value);
        node.x = clamp((x - panOffset.value.x) / zoomLevel.value, minX, maxX);
        node.y = clamp((y - panOffset.value.y) / zoomLevel.value, minY, maxY);
      }
    }, { resetPlayback: false });
    return;
  }
  if (!panSession || event.pointerId !== panSession.pointerId) return;
  const bounds = svgRef.value.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  panOffset.value = constrainPan({
    x: panSession.origin.x + ((event.clientX - panSession.startX) * GRAPH_VIEWBOX.width) / bounds.width,
    y: panSession.origin.y + ((event.clientY - panSession.startY) * GRAPH_VIEWBOX.height) / bounds.height,
  });
}

function handleCanvasPointerUp(event) {
  if (dragSession && event.pointerId === dragSession.pointerId) {
    dragSession = null;
    saveEditorText();
    resetPlayback();
  }
  if (panSession && event.pointerId === panSession.pointerId) panSession = null;
}

function zoomAtPoint(factor, clientX = null, clientY = null) {
  const bounds = svgRef.value?.getBoundingClientRect();
  if (!bounds) return;
  const x = clientX === null ? GRAPH_VIEWBOX.width / 2 : ((clientX - bounds.left) / bounds.width) * GRAPH_VIEWBOX.width;
  const y = clientY === null ? GRAPH_VIEWBOX.height / 2 : ((clientY - bounds.top) / bounds.height) * GRAPH_VIEWBOX.height;
  const nextZoom = Math.max(0.5, Math.min(2.5, zoomLevel.value * factor));
  const worldX = (x - panOffset.value.x) / zoomLevel.value;
  const worldY = (y - panOffset.value.y) / zoomLevel.value;
  zoomLevel.value = nextZoom;
  panOffset.value = constrainPan({ x: x - worldX * nextZoom, y: y - worldY * nextZoom }, nextZoom);
}

function resetViewport() {
  zoomLevel.value = 1;
  panOffset.value = { x: 0, y: 0 };
}

function handleCanvasWheel(event) {
  zoomAtPoint(event.deltaY < 0 ? 1.12 : 1 / 1.12, event.clientX, event.clientY);
}

function handleEdgePointerDown(event, id) {
  if (event.button !== 0) return;
  event.preventDefault();
  event.stopPropagation();
  if (toolMode.value === 'delete') {
    removeEdge(id);
    return;
  }
  selectedEdgeId.value = id;
  selectedNodeId.value = null;
  connectStartId.value = null;
}

function chooseLayout(kind) {
  saveUndo();
  updateGraph((next) => {
    next.nodes = layoutGraph(kind, next.nodes, next.edges, next.directed, start.value);
  });
  graphMessage.value = `已应用${{ force: '力导向', circle: '圆形', tree: '树形', bipartite: '二分图', coords: '坐标' }[kind]}布局。`;
}

function importGraph() {
  try {
    const parsed = parseGraphInput(graphFormat.value, editorText.value, {
      directed: graph.value.directed,
      allowMultiEdges: graph.value.allowMultiEdges,
      oneIndexed: oneIndexed.value,
      previousNodes: graphNodes.value,
    });
    saveUndo();
    activeCase.value.graph = parsed;
    selectedNodeId.value = null;
    selectedEdgeId.value = null;
    connectStartId.value = null;
    ensureEndpoints();
    saveEditorText();
    resetPlayback();
    graphMessage.value = `已导入 ${parsed.nodes.length} 个节点和 ${parsed.edges.length} 条边。`;
  } catch (error) {
    graphMessage.value = `导入失败：${error.message}`;
  }
}

async function loadPointSetExample() {
  graphFormat.value = 'point_set';
  await nextTick();
  editorText.value = pointSetExample;
  graphMessage.value = '已填入点集示例，点击“导入图”可在画布上查看。';
}

async function copyGraphText() {
  try {
    await navigator.clipboard.writeText(serializeGraphInput(graphFormat.value, graph.value));
    graphMessage.value = '当前图数据已复制。';
  } catch {
    graphMessage.value = '复制失败，请在数据框中手动复制。';
  }
}

function downloadBlob(blob, fileName) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
}

function createSvgExport() {
  const svg = svgRef.value.cloneNode(true);
  svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  svg.setAttribute('width', String(GRAPH_VIEWBOX.width));
  svg.setAttribute('height', String(GRAPH_VIEWBOX.height));
  svg.querySelectorAll('.algo-edge-hit, .algo-node-distance, .algo-legend').forEach((element) => element.remove());
  const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
  style.textContent = `.algo-edges path{fill:none;stroke:#8996a3;stroke-width:2}.algo-weight{fill:#1f2328;stroke:#f6f8fa;stroke-width:6px;paint-order:stroke;font:600 14px sans-serif;text-anchor:middle}.algo-node circle{fill:#fff;stroke:#68717a;stroke-width:2}.algo-node-name{fill:#1f2328;text-anchor:middle;font:700 18px sans-serif}`;
  svg.prepend(style);
  return new XMLSerializer().serializeToString(svg);
}

function exportSvg() {
  downloadBlob(new Blob([createSvgExport()], { type: 'image/svg+xml;charset=utf-8' }), `${activeCase.value.name}.svg`);
}

async function exportPng() {
  const svgBlob = new Blob([createSvgExport()], { type: 'image/svg+xml;charset=utf-8' });
  const imageUrl = URL.createObjectURL(svgBlob);
  const image = new Image();
  try {
    image.src = imageUrl;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = GRAPH_VIEWBOX.width * 3;
    canvas.height = GRAPH_VIEWBOX.height * 3;
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('浏览器没有生成 PNG。');
    downloadBlob(blob, `${activeCase.value.name}.png`);
  } catch (error) {
    graphMessage.value = `PNG 导出失败：${error.message}`;
  } finally {
    URL.revokeObjectURL(imageUrl);
  }
}

function edgePairKey(edge) {
  return graph.value.directed || edge.from === edge.to ? `${edge.from}>${edge.to}` : [edge.from, edge.to].sort().join('>');
}

function edgePath(edge) {
  const from = nodePosition.value.get(edge.from);
  const to = nodePosition.value.get(edge.to);
  if (!from || !to) return '';
  if (edge.from === edge.to) {
    const loopIndex = graphEdges.value.filter((item) => item.from === edge.from && item.to === edge.to).findIndex((item) => item.id === edge.id);
    const height = 70 + loopIndex * 18;
    return `M ${from.x - 12} ${from.y - 23} C ${from.x - height} ${from.y - height}, ${from.x + height} ${from.y - height}, ${from.x + 12} ${from.y - 23}`;
  }
  const siblings = graphEdges.value.filter((item) => edgePairKey(item) === edgePairKey(edge));
  const index = siblings.findIndex((item) => item.id === edge.id);
  if (siblings.length === 1) {
    if (!graph.value.directed) return `M ${from.x} ${from.y} L ${to.x} ${to.y}`;
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const distance = Math.max(1, Math.hypot(dx, dy));
    const trim = Math.min(36, distance * 0.4);
    return `M ${from.x} ${from.y} L ${to.x - (dx / distance) * trim} ${to.y - (dy / distance) * trim}`;
  }
  const offset = (index - (siblings.length - 1) / 2) * 28;
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const distance = Math.max(1, Math.hypot(dx, dy));
  const controlX = (from.x + to.x) / 2 - (dy / distance) * offset;
  const controlY = (from.y + to.y) / 2 + (dx / distance) * offset;
  if (!graph.value.directed) return `M ${from.x} ${from.y} Q ${controlX} ${controlY} ${to.x} ${to.y}`;
  const tangentX = to.x - controlX;
  const tangentY = to.y - controlY;
  const tangentLength = Math.max(1, Math.hypot(tangentX, tangentY));
  const trim = Math.min(36, tangentLength * 0.4);
  const endX = to.x - (tangentX / tangentLength) * trim;
  const endY = to.y - (tangentY / tangentLength) * trim;
  return `M ${from.x} ${from.y} Q ${controlX} ${controlY} ${endX} ${endY}`;
}

function edgeLabelPosition(edge) {
  const from = nodePosition.value.get(edge.from);
  const to = nodePosition.value.get(edge.to);
  if (edge.from === edge.to) {
    const loopIndex = graphEdges.value.filter((item) => item.from === edge.from && item.to === edge.to).findIndex((item) => item.id === edge.id);
    return { x: from.x, y: from.y - 64 - loopIndex * 18 };
  }
  return { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 - 9 };
}

function edgeClasses(edge) {
  return {
    'is-active-edge': frame.value.edge === edge.id,
    'is-path-edge': pathEdges.value.has(edge.id),
    'is-analysis-edge': analysisEdgeIds.value.has(edge.id),
    'is-selected-edge': selectedEdgeId.value === edge.id,
  };
}

function nodeClasses(id) {
  const group = analysisGroups.value.get(id);
  return {
    'is-start': id === start.value,
    'is-target': id === target.value,
    'is-frontier': frame.value.frontier.includes(id),
    'is-settled': frame.value.settled.includes(id),
    'is-current': frame.value.current === id,
    'is-path': frame.value.path.includes(id),
    'is-analysis-node': analysisNodeIds.value.has(id),
    'is-selected-node': selectedNodeId.value === id,
    'is-connect-start': connectStartId.value === id,
    [`analysis-group-${group}`]: group !== undefined,
  };
}

function stopPlayback() {
  playing.value = false;
  clearInterval(timer);
  timer = undefined;
}

function advance() {
  if (currentStep.value >= trace.value.length - 1) {
    stopPlayback();
    return;
  }
  currentStep.value += 1;
  if (currentStep.value >= trace.value.length - 1) stopPlayback();
}

function startPlayback() {
  if (currentStep.value >= trace.value.length - 1) currentStep.value = 0;
  stopPlayback();
  playing.value = true;
  timer = setInterval(advance, 850 / Number(playbackSpeed.value));
}

function togglePlayback() {
  if (playing.value) stopPlayback();
  else startPlayback();
}

function previousStep() {
  stopPlayback();
  currentStep.value = Math.max(0, currentStep.value - 1);
}

function nextStep() {
  stopPlayback();
  currentStep.value = Math.min(trace.value.length - 1, currentStep.value + 1);
}

function resetPlayback() {
  stopPlayback();
  currentStep.value = 0;
}

function formatDistance(distance) {
  return Number.isFinite(distance) ? String(distance) : '∞';
}

watch([algorithm, start, target, analysisMode], resetPlayback);
watch(graph, () => {
  saveEditorText();
  resetPlayback();
}, { deep: true });
watch(graphFormat, saveEditorText);
watch(playbackSpeed, () => {
  if (playing.value) startPlayback();
});
onBeforeUnmount(stopPlayback);
</script>

<template>
  <section class="algo-playback" aria-labelledby="algo-playback-title">
    <header class="algo-heading">
      <div>
        <p class="algo-eyebrow">ACM FOREVER / ALGORITHM PLAYBACK</p>
        <h1 id="algo-playback-title">让算法每一步都看得见</h1>
        <p class="algo-intro">选择 BFS 或 Dijkstra，观察代码执行、图状态和距离表如何同步变化。</p>
      </div>
      <RouterLink class="algo-forum-link" to="/forum.html">打开论坛 <span aria-hidden="true">↗</span></RouterLink>
    </header>

    <div class="algo-board">
      <div class="graph-case-strip" aria-label="多图画布">
        <div class="graph-case-tabs" role="tablist" aria-label="图案例">
          <div v-for="item in graphCases" :key="item.id" class="graph-case-tab">
            <button
              type="button"
              role="tab"
              :aria-selected="item.id === activeCaseId"
              :class="{ 'is-active-case': item.id === activeCaseId }"
              @click="switchCase(item.id)"
            >{{ item.name }}</button>
            <button
              v-if="graphCases.length > 1"
              type="button"
              class="graph-case-close"
              :aria-label="`关闭${item.name}`"
              @click="closeCase(item.id)"
            >×</button>
          </div>
        </div>
        <button type="button" class="graph-case-add" @click="addCase">＋ 新建画布</button>
      </div>

      <div class="algo-toolbar" aria-label="演示参数">
        <label>
          <span>算法</span>
          <select v-model="algorithm" aria-label="选择算法">
            <option value="bfs">BFS · 广度优先</option>
            <option value="dijkstra">Dijkstra · 最短路</option>
          </select>
        </label>
        <label>
          <span>起点</span>
          <select v-model="start" aria-label="选择起点">
            <option v-for="node in graphNodes" :key="node.id" :value="node.id">
              {{ node.id }}
            </option>
          </select>
        </label>
        <label>
          <span>终点</span>
          <select v-model="target" aria-label="选择终点">
            <option v-for="node in graphNodes" :key="node.id" :value="node.id">
              {{ node.id }}
            </option>
          </select>
        </label>
        <label class="algo-analysis-select">
          <span>图分析</span>
          <select v-model="analysisMode" aria-label="图分析结果">
            <option value="none">不显示</option>
            <option value="components">连通分量 / SCC</option>
            <option value="bridges">桥与割点</option>
            <option value="mst">最小生成树</option>
            <option value="bipartite">二分图检查</option>
            <option value="tree">树结构</option>
            <option value="hull">凸包</option>
          </select>
        </label>
        <label class="algo-graph-check"><input v-model="graph.directed" type="checkbox" /> 有向图</label>
        <p class="algo-mode-note">{{ description }}</p>
      </div>

      <div class="algo-workbench">
        <section class="algo-graph-panel" aria-label="图状态">
          <div class="algo-panel-heading">
            <h2>图状态</h2>
            <span>{{ graph.directed ? '有向图' : '无向图' }} · {{ graphNodes.length }} 个节点 · {{ graphEdges.length }} 条边</span>
          </div>
          <div class="graph-edit-toolbar" aria-label="图编辑工具">
            <div class="graph-tool-buttons" role="group" aria-label="画布工具">
              <button type="button" :aria-pressed="toolMode === 'select'" @click="toolMode = 'select'; connectStartId = null">选择 / 拖动</button>
              <button type="button" :aria-pressed="toolMode === 'connect'" @click="toolMode = 'connect'; connectStartId = null">添加边</button>
              <button type="button" :aria-pressed="toolMode === 'delete'" @click="toolMode = 'delete'; connectStartId = null">删除对象</button>
              <button type="button" @click="addNode">＋ 节点</button>
              <button type="button" :disabled="undoHistory.length === 0" @click="undoGraph">撤销</button>
            </div>
            <label class="graph-layout-select">
              <span>布局</span>
              <select aria-label="图布局" @change="chooseLayout($event.target.value)">
                <option value="force">力导向</option>
                <option value="circle">圆形</option>
                <option value="tree">树形</option>
                <option value="bipartite">二分图</option>
                <option value="coords">保留坐标</option>
              </select>
            </label>
            <div class="graph-view-controls" role="group" aria-label="画布缩放">
              <button type="button" aria-label="缩小画布" @click="zoomAtPoint(1 / 1.2)">−</button>
              <span>{{ Math.round(zoomLevel * 100) }}%</span>
              <button type="button" aria-label="放大画布" @click="zoomAtPoint(1.2)">＋</button>
              <button type="button" @click="resetViewport">适应画布</button>
            </div>
          </div>
          <svg
            ref="svgRef"
            class="algo-graph"
            viewBox="0 0 832 420"
            role="img"
            :aria-label="`${algorithm === 'bfs' ? 'BFS' : 'Dijkstra'} 交互式图编辑画布`"
            :class="{ 'is-connect-mode': toolMode === 'connect', 'is-delete-mode': toolMode === 'delete' }"
            @pointerdown="handleCanvasPointerDown"
            @pointermove="handleCanvasPointerMove"
            @pointerup="handleCanvasPointerUp"
            @pointercancel="handleCanvasPointerUp"
            @wheel.prevent="handleCanvasWheel"
          >
            <defs>
              <marker id="algo-edge-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M 0 0 L 8 4 L 0 8 z" />
              </marker>
            </defs>
            <g class="graph-viewport" :transform="viewportTransform">
            <g class="algo-edges">
              <g v-for="edge in graphEdges" :key="edge.id" class="algo-edge-group">
                <path
                  class="algo-edge-hit"
                  :d="edgePath(edge)"
                  tabindex="0"
                  role="button"
                  :aria-label="`边 ${edge.from} 到 ${edge.to}，权重 ${edge.weight}`"
                  @pointerdown="handleEdgePointerDown($event, edge.id)"
                  @keydown.delete.prevent="removeEdge(edge.id)"
                />
                <path
                  class="algo-edge-path"
                  :d="edgePath(edge)"
                  :class="edgeClasses(edge)"
                  :marker-end="graph.directed ? 'url(#algo-edge-arrow)' : undefined"
                  aria-hidden="true"
                />
                <text v-if="algorithm === 'dijkstra' || toolMode === 'select'" class="algo-weight" v-bind="edgeLabelPosition(edge)">
                  {{ edge.weight }}
                </text>
              </g>
            </g>
            <g
              v-for="node in graphNodes"
              :key="node.id"
              class="algo-node"
              :class="nodeClasses(node.id)"
              role="button"
              tabindex="0"
              :aria-label="`节点 ${node.label}，距离 ${formatDistance(frame.distance[node.id])}`"
              :aria-pressed="selectedNodeId === node.id"
              @pointerdown.stop="handleNodePointerDown($event, node.id)"
              @keydown.enter.prevent="selectedNodeId = node.id"
              @keydown.delete.prevent="removeNode(node.id)"
            >
              <circle :cx="node.x" :cy="node.y" r="28" />
              <text class="algo-node-name" :x="node.x" :y="node.y + 5">{{ node.label }}</text>
              <text class="algo-node-distance" :x="node.x" :y="node.y + 47">
                {{ formatDistance(frame.distance[node.id]) }}
              </text>
            </g>
            </g>
          </svg>
          <ul class="algo-legend" aria-label="图例">
            <li><i class="legend-current" />当前节点</li>
            <li><i class="legend-frontier" />待访问</li>
            <li><i class="legend-settled" />已处理</li>
            <li><i class="legend-path" />最终路径</li>
          </ul>
          <section v-if="selectedNode || selectedEdge" class="graph-inspector" aria-label="所选图对象">
            <template v-if="selectedNode">
              <strong>节点 {{ selectedNode.id }}</strong>
              <label>显示名称 <input v-model="selectedNode.label" maxlength="24" @focus="saveUndo" /></label>
              <button type="button" class="graph-danger-button" @click="removeNode(selectedNode.id)">删除节点</button>
            </template>
            <template v-else-if="selectedEdge">
              <strong>边 {{ selectedEdge.from }} → {{ selectedEdge.to }}</strong>
              <label>权重 <input v-model.number="selectedEdge.weight" type="number" step="any" @focus="saveUndo" /></label>
              <button type="button" class="graph-danger-button" @click="removeEdge(selectedEdge.id)">删除边</button>
            </template>
          </section>
          <p v-if="analysisMode !== 'none'" class="graph-analysis-result" role="status">
            {{ analysisResult.summary }}
          </p>
          <details class="graph-io-panel">
            <summary>图数据导入与导出</summary>
            <div class="graph-io-controls">
              <label>格式
                <select v-model="graphFormat" aria-label="图数据格式">
                  <option value="edge_list">边表</option>
                  <option value="parent_array">父数组</option>
                  <option value="adj_list">邻接表</option>
                  <option value="coords">坐标</option>
                  <option value="point_set">点集坐标</option>
                </select>
              </label>
              <label v-if="graphFormat === 'parent_array' || graphFormat === 'point_set'" class="graph-io-check">
                <input v-model="oneIndexed" type="checkbox" />
                {{ graphFormat === 'point_set' ? '两列坐标自动从 1 编号' : '父数组从 1 开始编号' }}
              </label>
              <label class="graph-io-check"><input v-model="graph.allowMultiEdges" type="checkbox" /> 允许重边与自环</label>
              <button v-if="graphFormat === 'point_set'" type="button" @click="loadPointSetExample">填入点集示例</button>
              <button type="button" @click="importGraph">导入图</button>
              <button type="button" @click="copyGraphText">复制图数据</button>
              <button type="button" @click="exportSvg">导出 SVG</button>
              <button type="button" @click="exportPng">导出 PNG</button>
            </div>
            <textarea v-model="editorText" rows="5" spellcheck="false" aria-label="图数据文本" />
          </details>
          <p class="graph-editor-message" role="status" aria-live="polite">{{ graphMessage }}</p>
        </section>

        <section class="algo-code-panel" aria-label="算法代码">
          <div class="algo-panel-heading">
            <h2>{{ algorithm === 'bfs' ? '广度优先搜索' : 'Dijkstra 最短路' }}</h2>
            <span>C++ · 逐行执行</span>
          </div>
          <ol class="algo-code" aria-label="逐步执行代码">
            <li
              v-for="(line, index) in code"
              :key="`${algorithm}-${index}`"
              :class="{ 'is-active-line': frame.line === index + 1 }"
              :aria-current="frame.line === index + 1 ? 'step' : undefined"
            >
              <code>{{ line }}</code>
            </li>
          </ol>
        </section>
      </div>

      <div class="algo-runtime">
        <section class="algo-frontier-panel" :aria-label="algorithm === 'bfs' ? '队列状态' : '候选节点'">
          <div class="algo-panel-heading">
            <h2>{{ algorithm === 'bfs' ? '队列' : '待确定距离' }}</h2>
            <span>{{ frame.frontier.length }} 个节点</span>
          </div>
          <ol class="algo-frontier">
            <li v-for="(id, index) in frame.frontier" :key="id">
              <span>{{ id }}</span>
              <small v-if="algorithm === 'dijkstra'">dist {{ formatDistance(frame.distance[id]) }}</small>
              <small v-else>第 {{ frame.distance[id] }} 层</small>
              <span class="frontier-position">{{ index === 0 ? '队首' : `#${index + 1}` }}</span>
            </li>
            <li v-if="frame.frontier.length === 0" class="frontier-empty">当前没有待处理节点</li>
          </ol>
        </section>

        <section class="algo-distance-panel" aria-label="距离与前驱">
          <div class="algo-panel-heading">
            <h2>{{ algorithm === 'bfs' ? '边数距离' : '最短距离' }}</h2>
            <span>{{ frame.settled.length }} 个节点已处理</span>
          </div>
          <div class="algo-distance-grid">
            <div v-for="node in graphNodes" :key="node.id" class="algo-distance-cell">
              <strong>{{ node.id }}</strong>
              <span>{{ formatDistance(frame.distance[node.id]) }}</span>
              <small>prev {{ frame.previous[node.id] || '—' }}</small>
            </div>
          </div>
          <p class="algo-path-result"><span>当前路径</span><strong>{{ pathText }}</strong></p>
        </section>
      </div>

      <div class="algo-step-summary" role="status" aria-live="polite">
        <span class="algo-step-count">{{ currentStep + 1 }} / {{ trace.length }}</span>
        <p>{{ frame.message }}</p>
        <span v-if="frame.done" class="algo-finished">演示结束</span>
      </div>

      <div class="algo-controls" aria-label="播放控制">
        <div class="algo-control-buttons">
          <button type="button" class="algo-play-button" @click="togglePlayback">
            {{ playing ? '暂停' : currentStep >= trace.length - 1 ? '重新播放' : '播放' }}
          </button>
          <button type="button" :disabled="currentStep === 0" @click="previousStep">上一步</button>
          <button type="button" :disabled="currentStep >= trace.length - 1" @click="nextStep">下一步</button>
          <button type="button" @click="resetPlayback">重置</button>
        </div>
        <label class="algo-speed-select">
          <span>速度</span>
          <select v-model="playbackSpeed" aria-label="播放速度">
            <option value="0.5">0.5×</option>
            <option value="1">1×</option>
            <option value="2">2×</option>
          </select>
        </label>
      </div>

      <label class="algo-timeline">
        <span>执行进度</span>
        <input v-model.number="currentStep" type="range" min="0" :max="trace.length - 1" step="1" aria-label="执行步骤" @input="stopPlayback" />
        <span>{{ Math.round(progress) }}%</span>
      </label>
    </div>
  </section>
</template>

<style scoped>
.algo-playback {
  color: var(--gh-fg, #1f2328);
  font-family: var(--gh-font, system-ui, sans-serif);
}

.algo-heading {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 24px;
  margin: 0 0 18px;
}

.algo-eyebrow {
  margin: 0 0 8px;
  color: var(--gh-fg-muted, #656d76);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.12em;
}

.algo-heading h1 {
  margin: 0;
  font-size: clamp(1.45rem, 2.6vw, 2.25rem);
  line-height: 1.2;
  letter-spacing: -0.035em;
}

.algo-intro {
  margin: 9px 0 0;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.9rem;
}

.algo-forum-link {
  flex: 0 0 auto;
  padding: 8px 12px;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 6px;
  color: var(--gh-link, #0969da);
  font-size: 0.82rem;
  font-weight: 600;
}

.algo-forum-link:focus-visible,
.algo-toolbar select:focus-visible,
.algo-controls button:focus-visible,
.algo-speed-select select:focus-visible,
.algo-timeline input:focus-visible {
  outline: 3px solid var(--gh-link, #0969da);
  outline-offset: 2px;
}

.algo-board {
  overflow: hidden;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 10px;
  background: var(--gh-panel, #fff);
  box-shadow: 0 1px 2px rgb(31 35 40 / 5%);
}

.algo-toolbar,
.algo-controls,
.algo-timeline,
.algo-step-summary,
.graph-case-strip {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 16px;
}

.algo-toolbar {
  flex-wrap: wrap;
  border-bottom: 1px solid var(--gh-border, #d1d9e0);
  background: var(--gh-canvas, #f6f8fa);
}

.graph-case-strip {
  min-height: 48px;
  justify-content: space-between;
  padding-top: 7px;
  padding-bottom: 7px;
  border-bottom: 1px solid var(--gh-border, #d1d9e0);
}

.graph-case-tabs,
.graph-case-tab,
.graph-tool-buttons {
  display: flex;
  align-items: center;
  gap: 5px;
}

.graph-case-tab {
  gap: 0;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 6px;
  overflow: hidden;
}

.graph-case-tab button,
.graph-case-add,
.graph-tool-buttons button,
.graph-layout-select select,
.graph-inspector button,
.graph-io-controls button,
.graph-io-controls select {
  min-height: 31px;
  padding: 5px 9px;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 5px;
  background: var(--gh-btn-bg, #f6f8fa);
  color: var(--gh-fg, #1f2328);
  font: inherit;
  font-size: 0.72rem;
  cursor: pointer;
}

.graph-case-tab button { border: 0; border-radius: 0; }
.graph-case-tab button.is-active-case { background: var(--gh-panel, #fff); color: var(--gh-link, #0969da); font-weight: 650; }
.graph-case-tab .graph-case-close { padding-inline: 7px; color: var(--gh-fg-muted, #656d76); }
.graph-case-add { color: var(--gh-link, #0969da); }

.algo-toolbar label,
.algo-speed-select {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.78rem;
  font-weight: 600;
}

.algo-toolbar select,
.algo-speed-select select {
  min-height: 34px;
  padding: 5px 28px 5px 9px;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 6px;
  background: var(--gh-panel, #fff);
  color: var(--gh-fg, #1f2328);
  font: inherit;
  font-weight: 500;
}

.algo-graph-check,
.graph-io-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.73rem;
}

.algo-playback input:is([type='checkbox'], [type='range']) {
  min-height: 0;
  padding: 0;
  border: 0;
  background: transparent;
  box-shadow: none;
}

.algo-playback input[type='checkbox'] {
  cursor: pointer;
  flex: none;
  min-width: 0;
  margin: 0;
  width: 15px;
  height: 15px;
  accent-color: var(--gh-link, #0969da);
}

.algo-mode-note {
  margin: 0 0 0 auto;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.76rem;
}

.algo-workbench {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(300px, 0.88fr);
  min-height: 360px;
}

.algo-graph-panel,
.algo-code-panel,
.algo-frontier-panel,
.algo-distance-panel {
  min-width: 0;
  padding: 15px 16px;
}

.algo-graph-panel {
  border-right: 1px solid var(--gh-border, #d1d9e0);
}

.algo-panel-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.algo-panel-heading h2 {
  margin: 0;
  font-size: 0.86rem;
  font-weight: 650;
}

.algo-panel-heading > span {
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.7rem;
}

.graph-edit-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0 0 9px;
}

.graph-tool-buttons { flex-wrap: wrap; }
.graph-tool-buttons button[aria-pressed='true'] { border-color: var(--gh-link, #0969da); color: var(--gh-link, #0969da); background: color-mix(in srgb, var(--gh-link, #0969da) 9%, var(--gh-panel, #fff)); }
.graph-tool-buttons button:disabled { cursor: not-allowed; opacity: 0.5; }
.graph-layout-select { display: inline-flex; align-items: center; gap: 6px; color: var(--gh-fg-muted, #656d76); font-size: 0.72rem; }
.graph-layout-select select { min-height: 30px; }
.graph-view-controls { display: inline-flex; align-items: center; gap: 4px; color: var(--gh-fg-muted, #656d76); font: 0.68rem var(--gh-mono, ui-monospace, monospace); }
.graph-view-controls button { min-height: 29px; padding: 4px 8px; border: 1px solid var(--gh-border, #d1d9e0); border-radius: 5px; background: var(--gh-btn-bg, #f6f8fa); color: var(--gh-fg, #1f2328); font: inherit; cursor: pointer; }
.graph-view-controls button:hover { border-color: var(--gh-link, #0969da); }

.algo-graph {
  display: block;
  width: 100%;
  min-height: 245px;
  max-height: 390px;
  overflow: hidden;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 7px;
  background:
    radial-gradient(circle, color-mix(in srgb, var(--gh-fg-muted, #656d76) 20%, transparent) 1px, transparent 1.5px)
      0 0 / 20px 20px,
    var(--gh-canvas-inset, #f6f8fa);
  touch-action: none;
  cursor: grab;
}

.algo-graph.is-connect-mode { cursor: crosshair; }
.algo-graph:active { cursor: grabbing; }

.algo-edge-path {
  fill: none;
  stroke: var(--gh-border-strong, #afb8c1);
  stroke-width: 2;
  pointer-events: none;
  transition: stroke 160ms ease, stroke-width 160ms ease;
}

.algo-edge-hit { fill: none; stroke: transparent; stroke-width: 18; pointer-events: stroke; cursor: pointer; }
.algo-edge-hit:hover + .algo-edge-path,
.algo-edge-hit:focus-visible + .algo-edge-path { stroke: var(--gh-link, #0969da); stroke-width: 4; }
.algo-edge-hit:focus-visible { outline: none; }
.algo-edge-path.is-active-edge {
  stroke: var(--gh-attention, #bf8700);
  stroke-width: 4;
}

.algo-edge-path.is-path-edge {
  stroke: var(--gh-success-emphasis, #1f883d);
  stroke-width: 5;
}

.algo-edge-path.is-analysis-edge { stroke: var(--gh-link, #0969da); stroke-width: 4; }
.algo-edge-path.is-selected-edge { stroke: var(--gh-attention, #bf8700); stroke-width: 5; }
.algo-graph.is-connect-mode .algo-node { cursor: crosshair; }
.algo-graph.is-delete-mode .algo-node, .algo-graph.is-delete-mode .algo-edge-hit { cursor: not-allowed; }
.algo-graph marker path { fill: var(--gh-border-strong, #afb8c1); }

.algo-weight {
  fill: var(--gh-fg, #1f2328);
  stroke: var(--gh-canvas-inset, #f6f8fa);
  stroke-width: 7px;
  paint-order: stroke;
  font-size: 16px;
  font-weight: 650;
  text-anchor: middle;
}

.algo-node circle {
  fill: var(--gh-panel, #fff);
  stroke: var(--gh-border-strong, #afb8c1);
  stroke-width: 2;
  transition: fill 160ms ease, stroke 160ms ease, transform 160ms ease;
}

.algo-node.is-start:not(.is-current):not(.is-path) circle {
  fill: color-mix(in srgb, var(--gh-link, #0969da) 12%, var(--gh-panel, #fff));
  stroke: var(--gh-link, #0969da);
}

.algo-node.is-target:not(.is-path) circle {
  stroke: var(--gh-attention, #bf8700);
  stroke-width: 3;
}

.algo-node.is-frontier circle {
  fill: color-mix(in srgb, var(--gh-attention, #bf8700) 17%, var(--gh-panel, #fff));
  stroke: var(--gh-attention, #bf8700);
}

.algo-node.is-settled circle {
  fill: color-mix(in srgb, var(--gh-link, #0969da) 12%, var(--gh-panel, #fff));
  stroke: var(--gh-link, #0969da);
}

.algo-node.is-current circle {
  fill: var(--gh-link, #0969da);
  stroke: var(--gh-link, #0969da);
  stroke-width: 3;
}

.algo-node.is-path circle {
  fill: color-mix(in srgb, var(--gh-success-emphasis, #1f883d) 18%, var(--gh-panel, #fff));
  stroke: var(--gh-success-emphasis, #1f883d);
  stroke-width: 3;
}

.algo-node.is-current.is-path circle {
  fill: var(--gh-success-emphasis, #1f883d);
}

.algo-node.is-selected-node circle { stroke: var(--gh-link, #0969da); stroke-width: 4; }
.algo-node.is-connect-start circle { stroke: var(--gh-attention, #bf8700); stroke-width: 5; }
.algo-node.is-analysis-node:not(.is-current):not(.is-path) circle { stroke: var(--gh-success-emphasis, #1f883d); stroke-width: 3; }
.algo-node.analysis-group-0:not(.is-current):not(.is-path) circle { fill: color-mix(in srgb, var(--gh-link, #0969da) 14%, var(--gh-panel, #fff)); }
.algo-node.analysis-group-1:not(.is-current):not(.is-path) circle { fill: color-mix(in srgb, var(--gh-attention, #bf8700) 16%, var(--gh-panel, #fff)); }
.algo-node.analysis-group-2:not(.is-current):not(.is-path) circle { fill: color-mix(in srgb, var(--gh-success-emphasis, #1f883d) 14%, var(--gh-panel, #fff)); }

.algo-node-name,
.algo-node-distance {
  fill: var(--gh-fg, #1f2328);
  text-anchor: middle;
  pointer-events: none;
}

.algo-node-name {
  font-size: 18px;
  font-weight: 700;
}

.algo-node-distance {
  fill: var(--gh-fg-muted, #656d76);
  font-family: var(--gh-mono, ui-monospace, monospace);
  font-size: 13px;
  font-weight: 600;
}

.algo-node.is-current .algo-node-name,
.algo-node.is-path .algo-node-name {
  fill: var(--gh-fg, #1f2328);
}

.algo-node.is-current:not(.is-path) .algo-node-name {
  fill: var(--gh-panel, #fff);
}

.graph-inspector,
.graph-analysis-result,
.graph-io-panel {
  margin-top: 10px;
  padding: 9px 10px;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 6px;
  background: var(--gh-canvas, #f6f8fa);
}

.graph-inspector { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; font-size: 0.72rem; }
.graph-inspector label { display: flex; align-items: center; gap: 6px; color: var(--gh-fg-muted, #656d76); }
.graph-inspector input { min-width: 0; width: min(200px, 35vw); min-height: 30px; padding: 4px 7px; border: 1px solid var(--gh-border, #d1d9e0); border-radius: 5px; background: var(--gh-panel, #fff); color: var(--gh-fg, #1f2328); }
.graph-inspector .graph-danger-button { margin-left: auto; color: var(--gh-danger-fg, #d1242f); }
.graph-analysis-result { color: var(--gh-fg-muted, #656d76); font-size: 0.75rem; }
.graph-io-panel summary { color: var(--gh-fg, #1f2328); font-size: 0.76rem; font-weight: 600; cursor: pointer; }
.graph-io-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin: 10px 0; }
.graph-io-controls label:not(.graph-io-check) { display: flex; align-items: center; gap: 6px; color: var(--gh-fg-muted, #656d76); font-size: 0.72rem; }
.graph-io-panel textarea { display: block; width: 100%; min-height: 90px; padding: 9px; border: 1px solid var(--gh-border, #d1d9e0); border-radius: 5px; background: var(--gh-canvas-inset, #f6f8fa); color: var(--gh-fg, #1f2328); font: 0.72rem/1.55 var(--gh-mono, ui-monospace, monospace); resize: vertical; }
.graph-editor-message { margin: 9px 0 0; padding-block: 7px; color: var(--gh-fg-muted, #656d76); font-size: 0.7rem; }

.algo-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 7px 15px;
  padding: 0;
  margin: 11px 0 0;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.7rem;
  list-style: none;
}

.algo-legend li {
  display: flex;
  align-items: center;
  gap: 6px;
}

.algo-legend i {
  width: 9px;
  height: 9px;
  border: 1px solid var(--gh-border-strong, #afb8c1);
  border-radius: 50%;
  background: var(--gh-panel, #fff);
}

.algo-legend .legend-current { background: var(--gh-link, #0969da); border-color: var(--gh-link, #0969da); }
.algo-legend .legend-frontier { background: var(--gh-attention, #bf8700); border-color: var(--gh-attention, #bf8700); }
.algo-legend .legend-settled { background: color-mix(in srgb, var(--gh-link, #0969da) 12%, var(--gh-panel, #fff)); border-color: var(--gh-link, #0969da); }
.algo-legend .legend-path { background: var(--gh-success-emphasis, #1f883d); border-color: var(--gh-success-emphasis, #1f883d); }

.algo-code-panel {
  border-left: 1px solid var(--gh-border, #d1d9e0);
  background: var(--gh-canvas, #f6f8fa);
}

.algo-code {
  --algo-code-font: 'Cascadia Code', 'Cascadia Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  display: grid;
  gap: 2px;
  padding: 0;
  margin: 0;
  color: var(--gh-fg-muted, #656d76);
  counter-reset: line;
  font-family: var(--algo-code-font);
  font-size: clamp(0.72rem, 0.88vw, 0.82rem);
  font-variant-ligatures: none;
  line-height: 1.65;
  list-style: none;
}

.algo-code li {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  min-width: 0;
  padding: 1px 8px;
  border-left: 2px solid transparent;
  border-radius: 3px;
  overflow-wrap: anywhere;
}

.algo-code li::before {
  color: var(--gh-fg-subtle, #818b98);
  content: counter(line);
  counter-increment: line;
  text-align: right;
}

.algo-code code {
  padding-left: 9px;
  color: inherit;
  font: inherit;
  white-space: pre-wrap;
}

.algo-code li.is-active-line {
  border-left-color: var(--gh-link, #0969da);
  background: color-mix(in srgb, var(--gh-link, #0969da) 12%, var(--gh-panel, #fff));
  color: var(--gh-fg, #1f2328);
}

.algo-runtime {
  display: grid;
  grid-template-columns: minmax(220px, 0.82fr) minmax(0, 1.18fr);
  border-top: 1px solid var(--gh-border, #d1d9e0);
}

.algo-frontier-panel {
  border-right: 1px solid var(--gh-border, #d1d9e0);
}

.algo-frontier {
  display: grid;
  gap: 5px;
  max-height: 132px;
  padding: 0;
  margin: 0;
  overflow: auto;
  list-style: none;
}

.algo-frontier li {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  min-height: 27px;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.73rem;
}

.algo-frontier li > span:first-child {
  display: grid;
  width: 23px;
  height: 23px;
  place-items: center;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 50%;
  background: var(--gh-canvas, #f6f8fa);
  color: var(--gh-fg, #1f2328);
  font-weight: 700;
}

.algo-frontier small { font-family: var(--gh-mono, ui-monospace, monospace); }
.algo-frontier .frontier-position { color: var(--gh-fg-subtle, #818b98); font-size: 0.65rem; }
.algo-frontier .frontier-empty { display: block; padding: 5px 0; color: var(--gh-fg-subtle, #818b98); }

.algo-distance-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(38px, 1fr));
  gap: 5px;
}

.algo-distance-cell {
  display: grid;
  justify-items: center;
  gap: 3px;
  padding: 7px 3px;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 5px;
  background: var(--gh-canvas, #f6f8fa);
}

.algo-distance-cell strong { font-size: 0.71rem; }
.algo-distance-cell span { font-family: var(--gh-mono, ui-monospace, monospace); font-size: 0.8rem; font-weight: 700; }
.algo-distance-cell small { color: var(--gh-fg-subtle, #818b98); font-size: 0.58rem; }

.algo-path-result {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 8px 0 0;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.69rem;
}

.algo-path-result strong {
  color: var(--gh-success-emphasis, #1f883d);
  font-family: var(--gh-mono, ui-monospace, monospace);
  font-weight: 650;
}

.algo-step-summary {
  min-height: 45px;
  border-top: 1px solid var(--gh-border, #d1d9e0);
  background: var(--gh-canvas, #f6f8fa);
}

.algo-step-count,
.algo-finished {
  flex: 0 0 auto;
  color: var(--gh-fg-muted, #656d76);
  font-family: var(--gh-mono, ui-monospace, monospace);
  font-size: 0.68rem;
}

.algo-step-summary p {
  flex: 1;
  margin: 0;
  color: var(--gh-fg, #1f2328);
  font-size: 0.78rem;
}

.algo-finished { color: var(--gh-success-emphasis, #1f883d); font-family: var(--gh-font, system-ui, sans-serif); }

.algo-controls {
  flex-wrap: wrap;
  justify-content: space-between;
}

.algo-control-buttons { display: flex; flex-wrap: wrap; gap: 7px; }

.algo-controls button {
  min-height: 32px;
  padding: 5px 11px;
  border: 1px solid var(--gh-border, #d1d9e0);
  border-radius: 6px;
  background: var(--gh-btn-bg, #f6f8fa);
  color: var(--gh-fg, #1f2328);
  font: inherit;
  font-size: 0.75rem;
  cursor: pointer;
}

.algo-controls button:hover:not(:disabled) { background: var(--gh-canvas-inset, #eaeef2); }
.algo-controls button:disabled { color: var(--gh-fg-subtle, #818b98); cursor: not-allowed; opacity: 0.65; }
.algo-controls .algo-play-button { border-color: var(--gh-success-emphasis, #1f883d); background: var(--gh-success-emphasis, #1f883d); color: #fff; }
.algo-controls .algo-play-button:hover { background: var(--gh-success-hover, #1a7f37); }

.algo-timeline {
  padding-top: 0;
  color: var(--gh-fg-muted, #656d76);
  font-size: 0.68rem;
}

.algo-timeline input {
  flex: 1;
  min-width: 80px;
  height: 18px;
  margin: 0;
  accent-color: var(--gh-link, #0969da);
  cursor: pointer;
}

@media (max-width: 920px) {
  .algo-workbench { grid-template-columns: minmax(0, 1fr); }
  .algo-graph-panel { border-right: 0; }
  .algo-code-panel { border-top: 1px solid var(--gh-border, #d1d9e0); border-left: 0; }
}

@media (max-width: 650px) {
  .algo-heading { align-items: flex-start; flex-direction: column; gap: 12px; }
  .algo-toolbar { gap: 9px; padding: 10px; }
  .algo-toolbar label:not(.algo-graph-check) { flex: 1 1 125px; justify-content: space-between; }
  .algo-toolbar select { max-width: 165px; }
  .graph-case-strip { align-items: flex-start; }
  .graph-case-tabs { max-width: calc(100vw - 170px); overflow-x: auto; }
  .graph-edit-toolbar { align-items: flex-start; flex-direction: column; }
  .graph-view-controls { margin-left: auto; }
  .graph-tool-buttons { gap: 4px; }
  .graph-tool-buttons button { padding-inline: 7px; font-size: 0.67rem; }
  .algo-mode-note { flex-basis: 100%; margin-left: 0; }
  .algo-graph-panel, .algo-code-panel, .algo-frontier-panel, .algo-distance-panel { padding: 12px 10px; }
  .algo-graph { min-height: 195px; }
  .algo-runtime { grid-template-columns: 1fr; }
  .algo-frontier-panel { border-right: 0; border-bottom: 1px solid var(--gh-border, #d1d9e0); }
  .algo-frontier { grid-template-columns: repeat(2, minmax(0, 1fr)); max-height: none; }
  .algo-distance-grid { grid-template-columns: repeat(7, minmax(34px, 1fr)); gap: 3px; }
  .algo-distance-cell { padding: 6px 2px; }
  .algo-step-summary { align-items: flex-start; padding: 10px; }
  .algo-step-count { padding-top: 1px; }
  .algo-controls { align-items: flex-start; padding: 10px; }
}

@media (prefers-reduced-motion: reduce) {
  .algo-edge-path, .algo-node circle { transition: none; }
}
</style>
