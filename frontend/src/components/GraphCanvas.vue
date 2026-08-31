<template>
  <div ref="containerRef" class="graph-canvas"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { DataSet, Network } from 'vis-network/standalone'
import type { GraphEdge, GraphNode } from '../types'

const props = defineProps<{ nodes: GraphNode[]; edges: GraphEdge[]; seedIds?: number[] }>()
const emit = defineEmits<{ (e: 'nodeClick', id: number): void }>()

const containerRef = ref<HTMLElement>()
let network: Network | null = null
let nodesDataset: DataSet<any> | null = null
let edgesDataset: DataSet<any> | null = null

// 实体类型配色
const GROUP_COLORS: Record<string, string> = {
  Product: '#e6a23c',
  Feature: '#409eff',
  Page: '#67c23a',
  Concept: '#909399',
  Community: '#f56c6c',
  Command: '#9a6fe0',
  Action: '#17c3b2',
  Rule: '#c0c4cc',
  Role: '#f39c12',
}

function nodeStyle(n: GraphNode, isSeed: boolean) {
  return {
    id: n.id,
    label: n.name,
    group: n.entity_type,
    title: `${n.entity_type}｜${n.description || ''}`,
    shape: isSeed ? 'dot' : 'dot',
    size: isSeed ? 18 : 10 + Math.min((n.mention_count || 1), 20) * 0.5,
    font: { face: 'Microsoft YaHei', size: 13 },
    borderWidth: isSeed ? 3 : 1,
  }
}

function edgeStyle(e: GraphEdge) {
  return {
    id: `${e.source}-${e.relation_type}-${e.target}`,
    from: e.source,
    to: e.target,
    label: e.relation_type,
    title: e.description,
    font: { size: 10, color: '#909399', face: 'Microsoft YaHei', strokeWidth: 0 },
    arrows: 'to',
    color: { color: '#c0c4cc', highlight: '#409eff' },
  }
}

function render() {
  if (!containerRef.value) return
  const seed = new Set(props.seedIds || [])
  const nodes = new DataSet(props.nodes.map((n) => nodeStyle(n, seed.has(n.id))))
  const edges = new DataSet(props.edges.map(edgeStyle))

  if (!network) {
    const groups: Record<string, { color: string }> = {}
    for (const [g, color] of Object.entries(GROUP_COLORS)) groups[g] = { color }
    network = new Network(
      containerRef.value,
      { nodes, edges },
      {
        groups,
        physics: { enabled: true, stabilization: { iterations: 200 } },
        interaction: { hover: true },
      },
    )
    network.on('click', (params: any) => {
      if (params.nodes?.length) emit('nodeClick', Number(params.nodes[0]))
    })
    nodesDataset = nodes
    edgesDataset = edges
  } else {
    nodesDataset?.clear()
    edgesDataset?.clear()
    nodesDataset?.add(props.nodes.map((n) => nodeStyle(n, seed.has(n.id))))
    edgesDataset?.add(props.edges.map(edgeStyle))
  }
}

onMounted(render)
watch(() => [props.nodes, props.edges], render, { deep: false })
onBeforeUnmount(() => network?.destroy())
</script>

<style scoped>
.graph-canvas {
  width: 100%;
  height: 100%;
  background: #fff;
  border-radius: 8px;
  border: 1px solid #e4e7ed;
}
</style>
