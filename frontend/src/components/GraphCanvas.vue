<template>
  <div class="frame">
    <div ref="canvas" class="graph-canvas" role="img" :aria-label="'知识图谱，共 ' + nodes.length + ' 个节点，' + edges.length + ' 条关系。可使用节点列表浏览详情。'"></div>
    <div class="controls">
      <button class="ops-icon-btn" aria-label="放大" @click="zoom(1.3)"><Plus :size="17"/></button>
      <button class="ops-icon-btn" aria-label="缩小" @click="zoom(0.75)"><Minus :size="17"/></button>
      <button class="ops-icon-btn" aria-label="适应画布" @click="graph?.fit()"><Scan :size="17"/></button>
    </div>
  </div>
</template>
<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Network } from 'vis-network/esnext'
import { Minus, Plus, Scan } from 'lucide-vue-next'
import { categories } from '../views/admin/admin'
import type { GraphEdge, GraphNode } from '../types'

const props = defineProps<{ nodes: GraphNode[]; edges: GraphEdge[]; seedIds?: number[] }>()
const emit = defineEmits<{ nodeClick: [id: number] }>()
const canvas = ref<HTMLElement>()
let graph: Network | undefined
let observer: MutationObserver | undefined

function zoom(factor: number) {
  if (graph) graph.moveTo({ scale: Math.min(4, Math.max(.1, graph.getScale() * factor)) })
}
function render() {
  if (!canvas.value || !graph) return
  const style = getComputedStyle(canvas.value)
  const color = (name: string) => style.getPropertyValue('--ame-' + name).trim()
  const seeds = new Set(props.seedIds)
  const nodes = props.nodes.map(n => {
    const fill = categories[n.entity_type]?.color || color('muted')
    return {
      id:n.id, label:n.name, size:seeds.has(n.id) ? 19 : 9 + Math.min(n.mention_count || 1,15) / 2,
      color: { background:fill, border:seeds.has(n.id) ? color('text') : color('surface'), highlight:{background:fill,border:color('brand')} },
      borderWidth:2, borderWidthSelected:4,
      font:{ face:'Microsoft YaHei', size:18, color:color('text'), strokeWidth:4, strokeColor:color('surface') },
    }
  })
  const edges = props.edges.map(e => ({
    from:e.source, to:e.target, label:e.relation_type,
    font:{ face:'Microsoft YaHei', size:15, color:color('muted'), strokeWidth:3, strokeColor:color('surface') },
    color:{ color:color('muted'), opacity:.7, highlight:color('brand'), hover:color('brand') },
  }))
  graph.setData({ nodes, edges })
}
onMounted(() => {
  if (!canvas.value) return
  graph = new Network(canvas.value, {}, {
    nodes:{ shape:'dot' },
    edges:{ arrows:{ to:{enabled:true,scaleFactor:.5} }, width:1.5, selectionWidth:2, smooth:{enabled:true,type:'continuous', roundness:.15} },
    physics:{ stabilization:{ iterations:180 }, barnesHut:{ springLength:125, avoidOverlap:.45, gravitationalConstant:-1300 } },
    interaction:{ hover:true, hoverConnectedEdges:true, selectConnectedEdges:true },
    layout:{ randomSeed:5 },
  })
  graph.on('click', ({ nodes }) => { if (nodes?.length) emit('nodeClick', Number(nodes[0])) })
  observer = new MutationObserver(render)
  observer.observe(document.documentElement, { attributes:true, attributeFilter:['class'] })
  render()
})
watch(() => [props.nodes,props.edges], render)
onBeforeUnmount(() => { observer?.disconnect(); graph?.destroy() })
</script>
<style scoped>
.frame { position:relative; height:clamp(400px,55vh,700px); border:1px solid var(--ame-border); border-radius:12px; overflow:hidden; background-image:radial-gradient(var(--ame-border) 1px,transparent 1px); background-size:18px 18px }
.graph-canvas { height:100%; width:100% }
.controls { position:absolute; bottom:12px; right:12px; background:var(--ame-surface); border-radius:10px; padding:3px; border:1px solid var(--ame-border); display:grid }
</style>
