import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationLinkDatum, type SimulationNodeDatum } from 'd3-force'
import { Maximize2, Minus, Plus } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from 'react'
import type { ClaimGraph, GraphNode, GraphNodeKind } from '../api/types'
import { useI18n } from '../i18n'
import { IconButton } from './Button'

interface SimNode extends SimulationNodeDatum {
  id: string
  node: GraphNode
}

interface SimLink extends SimulationLinkDatum<SimNode> {
  kind: string
}

export const KIND_COLOR: Record<GraphNodeKind, string> = {
  claim: '#4338ca',
  person: '#0369a1',
  phone: '#0f766e',
  bank: '#b45309',
  address: '#7c3aed',
  workshop: '#be185d',
  vehicle: '#475569',
}

const KINDS: GraphNodeKind[] = ['claim', 'person', 'phone', 'bank', 'address', 'workshop', 'vehicle']

function nodeColor(node: GraphNode): string {
  if (node.kind === 'claim' && node.historical) return node.outcome === 'FRAUD' ? '#b91c1c' : '#64748b'
  return KIND_COLOR[node.kind] ?? '#64748b'
}

/** Shape per kind, centred on (0, 0). */
export function NodeShape({ kind, size, color, root = false }: { kind: GraphNodeKind; size: number; color: string; root?: boolean }) {
  const stroke = root ? '#0f172a' : '#ffffff'
  const strokeWidth = root ? 3 : 1.5
  const s = size
  switch (kind) {
    case 'claim':
    case 'person':
      return <circle r={s} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
    case 'phone':
      return <polygon points={`0,${-s * 1.2} ${s * 1.2},0 0,${s * 1.2} ${-s * 1.2},0`} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
    case 'bank':
      return <rect x={-s} y={-s} width={s * 2} height={s * 2} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
    case 'address':
      return <polygon points={`0,${-s * 1.25} ${s * 1.15},${s * 0.85} ${-s * 1.15},${s * 0.85}`} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
    case 'workshop': {
      const pts = Array.from({ length: 6 }, (_, i) => {
        const a = (Math.PI / 3) * i
        return `${(Math.cos(a) * s * 1.1).toFixed(2)},${(Math.sin(a) * s * 1.1).toFixed(2)}`
      }).join(' ')
      return <polygon points={pts} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
    }
    case 'vehicle':
      return <rect x={-s * 1.4} y={-s * 0.8} width={s * 2.8} height={s * 1.6} rx={s * 0.4} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
    default:
      return <circle r={s} fill={color} stroke={stroke} strokeWidth={strokeWidth} />
  }
}

function claimIdOf(node: GraphNode): string | null {
  return node.kind === 'claim' && node.id.startsWith('claim:') ? node.id.slice(6) : null
}

function truncate(text: string, max = 22): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

interface View {
  x: number
  y: number
  k: number
}

export interface LinkGraphProps {
  graph: ClaimGraph
  onOpenClaim: (claimId: string) => void
  height?: number
}

/**
 * Link-analysis graph: a static d3-force layout (computed once per graph) rendered as SVG. Node colour and
 * shape encode the entity kind; the root claim is enlarged with a dark outline. Drag the background to pan,
 * use the wheel or buttons to zoom; claim nodes are keyboard-focusable links to the workbench.
 */
export function LinkGraph({ graph, onOpenClaim, height = 560 }: LinkGraphProps) {
  const { t, c } = useI18n()
  const svgRef = useRef<SVGSVGElement>(null)
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 })
  const [focusId, setFocusId] = useState<string | null>(null)
  const drag = useRef<{ startX: number; startY: number; viewX: number; viewY: number } | null>(null)

  const layout = useMemo(() => {
    const nodes: SimNode[] = graph.nodes.map((node) => (node.root ? { id: node.id, node, fx: 0, fy: 0 } : { id: node.id, node }))
    const ids = new Set(nodes.map((n) => n.id))
    const links: SimLink[] = graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => ({ source: e.source, target: e.target, kind: e.kind }))
    const simulation = forceSimulation<SimNode>(nodes)
      .force('link', forceLink<SimNode, SimLink>(links).id((d) => d.id).distance(90).strength(0.7))
      .force('charge', forceManyBody<SimNode>().strength(-420))
      .force('collide', forceCollide<SimNode>(34))
      .force('x', forceX<SimNode>(0).strength(0.05))
      .force('y', forceY<SimNode>(0).strength(0.05))
      .stop()
    for (let i = 0; i < 320; i++) simulation.tick()
    const xs = nodes.map((n) => n.x ?? 0)
    const ys = nodes.map((n) => n.y ?? 0)
    const bounds = { minX: Math.min(0, ...xs) - 70, maxX: Math.max(0, ...xs) + 70, minY: Math.min(0, ...ys) - 60, maxY: Math.max(0, ...ys) + 70 }
    return { nodes, links, bounds }
  }, [graph])

  useEffect(() => setView({ x: 0, y: 0, k: 1 }), [graph])

  // Wheel zoom needs a non-passive listener to keep the page from scrolling.
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    function onWheel(event: WheelEvent) {
      event.preventDefault()
      const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12
      setView((v) => ({ ...v, k: Math.max(0.3, Math.min(4, v.k * factor)) }))
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  }, [])

  const { bounds } = layout
  const width = bounds.maxX - bounds.minX
  const heightVb = bounds.maxY - bounds.minY
  const cx = bounds.minX + width / 2
  const cy = bounds.minY + heightVb / 2

  function onPointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    if ((event.target as Element).closest('[data-node]')) return
    drag.current = { startX: event.clientX, startY: event.clientY, viewX: view.x, viewY: view.y }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  function onPointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    if (!drag.current || !svgRef.current) return
    const rect = svgRef.current.getBoundingClientRect()
    const scale = Math.max(width / rect.width, heightVb / rect.height) / view.k
    const dx = (event.clientX - drag.current.startX) * scale
    const dy = (event.clientY - drag.current.startY) * scale
    setView((v) => ({ ...v, x: (drag.current?.viewX ?? 0) + dx, y: (drag.current?.viewY ?? 0) + dy }))
  }

  function onPointerUp(event: ReactPointerEvent<SVGSVGElement>) {
    drag.current = null
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
  }

  function onNodeKey(event: KeyboardEvent<SVGGElement>, claimId: string) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onOpenClaim(claimId)
    }
  }

  const byId = new Map(layout.nodes.map((n) => [n.id, n]))

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
        <div className="absolute top-2 right-2 z-10 flex gap-1 rounded-md border border-slate-200 bg-white p-1 shadow-(--shadow-card)">
          <IconButton label={t('graph.zoomIn')} icon={<Plus className="size-4" aria-hidden="true" />} onClick={() => setView((v) => ({ ...v, k: Math.min(4, v.k * 1.25) }))} />
          <IconButton label={t('graph.zoomOut')} icon={<Minus className="size-4" aria-hidden="true" />} onClick={() => setView((v) => ({ ...v, k: Math.max(0.3, v.k / 1.25) }))} />
          <IconButton label={t('graph.reset')} icon={<Maximize2 className="size-4" aria-hidden="true" />} onClick={() => setView({ x: 0, y: 0, k: 1 })} />
        </div>
        <svg
          ref={svgRef}
          role="img"
          aria-label={t('graph.aria', { nodes: graph.nodes.length, edges: graph.edges.length })}
          viewBox={`${bounds.minX} ${bounds.minY} ${width} ${heightVb}`}
          className="block w-full cursor-grab touch-none select-none active:cursor-grabbing"
          style={{ height }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          <g transform={`translate(${cx + view.x} ${cy + view.y}) scale(${view.k}) translate(${-cx} ${-cy})`}>
            <g>
              {layout.links.map((link, i) => {
                const s = typeof link.source === 'object' ? link.source : byId.get(String(link.source))
                const d = typeof link.target === 'object' ? link.target : byId.get(String(link.target))
                if (!s || !d) return null
                const shared = link.kind === 'phone' || link.kind === 'bank' || link.kind === 'address'
                return <line key={i} x1={s.x} y1={s.y} x2={d.x} y2={d.y} stroke={shared ? '#94a3b8' : '#cbd5e1'} strokeWidth={shared ? 2 : 1.25} />
              })}
            </g>
            {layout.nodes.map((sim) => {
              const node = sim.node
              const claimId = claimIdOf(node)
              const openable = !!claimId && !node.historical
              const size = node.root ? 20 : node.kind === 'claim' ? 14 : 10
              const label = node.kind === 'claim' ? `${node.label}${node.root ? ` (${t('graph.root')})` : node.historical ? ` · ${node.outcome ?? t('graph.historical')}` : ''}` : node.label
              return (
                <g
                  key={node.id}
                  data-node=""
                  transform={`translate(${sim.x ?? 0} ${sim.y ?? 0})`}
                  role={openable ? 'link' : undefined}
                  tabIndex={openable ? 0 : undefined}
                  aria-label={openable ? t('graph.openClaim', { label: node.label }) : undefined}
                  className={openable ? 'cursor-pointer outline-none' : undefined}
                  onClick={openable && claimId ? () => onOpenClaim(claimId) : undefined}
                  onKeyDown={openable && claimId ? (e) => onNodeKey(e, claimId) : undefined}
                  onFocus={openable ? () => setFocusId(node.id) : undefined}
                  onBlur={openable ? () => setFocusId((id) => (id === node.id ? null : id)) : undefined}
                >
                  <title>{`${c('graphKind', node.kind)}: ${node.label}${node.status ? ` · ${node.status}` : ''}`}</title>
                  {node.root ? <circle r={size + 8} fill="#4338ca" fillOpacity={0.15} /> : null}
                  <NodeShape kind={node.kind} size={size} color={nodeColor(node)} root={node.root} />
                  {focusId === node.id ? <circle r={size + 6} fill="none" stroke="#4f46e5" strokeWidth={3} strokeDasharray="4 3" /> : null}
                  <text
                    y={size + 14}
                    textAnchor="middle"
                    className="fill-slate-800"
                    style={{ fontSize: node.root ? 12 : 10.5, fontWeight: node.root || node.kind === 'claim' ? 600 : 400, paintOrder: 'stroke', stroke: '#f8fafc', strokeWidth: 3 }}
                  >
                    {truncate(label, node.kind === 'claim' ? 30 : 22)}
                  </text>
                </g>
              )
            })}
          </g>
        </svg>
      </div>
      <GraphLegend />
    </div>
  )
}

export function GraphLegend() {
  const { t, c } = useI18n()
  return (
    <div>
      <h3 className="mb-1 text-xs font-semibold tracking-wide text-slate-600 uppercase">{t('graph.legend')}</h3>
      <ul className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-slate-700">
        {KINDS.map((kind) => (
          <li key={kind} className="flex items-center gap-1.5">
            <svg width="22" height="22" viewBox="-12 -12 24 24" aria-hidden="true">
              <NodeShape kind={kind} size={kind === 'vehicle' ? 6 : 7} color={KIND_COLOR[kind]} />
            </svg>
            {c('graphKind', kind)}
          </li>
        ))}
        <li className="flex items-center gap-1.5">
          <svg width="22" height="22" viewBox="-12 -12 24 24" aria-hidden="true">
            <NodeShape kind="claim" size={7} color="#64748b" />
          </svg>
          {c('graphKind', 'claim')} ({t('graph.historical')})
        </li>
        <li className="flex items-center gap-1.5">
          <svg width="22" height="22" viewBox="-12 -12 24 24" aria-hidden="true">
            <circle r={10} fill="#4338ca" fillOpacity={0.15} />
            <NodeShape kind="claim" size={6} color="#4338ca" root />
          </svg>
          {t('graph.root')}
        </li>
      </ul>
    </div>
  )
}
