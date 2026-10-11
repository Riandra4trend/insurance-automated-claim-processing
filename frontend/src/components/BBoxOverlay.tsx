import type { BBox } from '../api/types'

export interface OverlayShape {
  id: string
  bbox?: BBox | null
  /** Normalised [[x, y], ...] polygon; drawn instead of the box when present. */
  polygon?: [number, number][] | null
  color: string
  /** Visible label chip at the top-left corner of the shape. */
  label?: string
  /** Tooltip (also the accessible text of the shape). */
  title?: string
  dashed?: boolean
  emphasis?: boolean
  fillOpacity?: number
}

export function isValidBox(bbox: unknown): bbox is BBox {
  return Array.isArray(bbox) && bbox.length === 4 && bbox.every((v) => typeof v === 'number' && Number.isFinite(v)) && bbox[2] > bbox[0] && bbox[3] > bbox[1]
}

function polygonBounds(points: [number, number][]): BBox | null {
  if (!points.length) return null
  const xs = points.map((p) => p[0])
  const ys = points.map((p) => p[1])
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
}

/**
 * Absolutely positioned overlay for normalised coordinates (0..1 of the page image): an SVG with
 * viewBox="0 0 1 1" and preserveAspectRatio="none" for shapes, plus HTML label chips positioned in percent
 * (text inside a stretched SVG would be distorted). Place it inside a relative wrapper sized like the image.
 */
export function BBoxOverlay({ shapes }: { shapes: OverlayShape[] }) {
  const drawable = shapes.filter((s) => (s.polygon && s.polygon.length >= 3) || isValidBox(s.bbox))
  if (!drawable.length) return null
  return (
    <div className="pointer-events-none absolute inset-0">
      <svg className="absolute inset-0 size-full overflow-visible" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
        {drawable.map((shape) => {
          // Colours go through `style` so CSS variables (design tokens) work in every browser.
          const common = {
            style: {
              fill: shape.color,
              fillOpacity: shape.fillOpacity ?? (shape.emphasis ? 0.18 : 0.08),
              stroke: shape.color,
              strokeWidth: shape.emphasis ? 3 : 1.5,
              strokeDasharray: shape.dashed ? '6 4' : undefined,
            },
            vectorEffect: 'non-scaling-stroke' as const,
          }
          if (shape.polygon && shape.polygon.length >= 3) {
            return (
              <polygon key={shape.id} points={shape.polygon.map(([x, y]) => `${x},${y}`).join(' ')} {...common}>
                {shape.title ? <title>{shape.title}</title> : null}
              </polygon>
            )
          }
          const [x0, y0, x1, y1] = shape.bbox as BBox
          return (
            <rect key={shape.id} x={x0} y={y0} width={x1 - x0} height={y1 - y0} {...common}>
              {shape.title ? <title>{shape.title}</title> : null}
            </rect>
          )
        })}
      </svg>
      {drawable
        .filter((shape) => shape.label)
        .map((shape) => {
          const box = shape.polygon && shape.polygon.length >= 3 ? polygonBounds(shape.polygon) : (shape.bbox as BBox)
          if (!box) return null
          const inside = box[1] < 0.06
          return (
            <span
              key={`label-${shape.id}`}
              className={`absolute max-w-[60%] truncate rounded px-1.5 py-0.5 text-[11px] leading-tight font-semibold text-white shadow ${inside ? '' : '-translate-y-full'}`}
              style={{ left: `${Math.max(0, Math.min(0.98, box[0])) * 100}%`, top: `${box[1] * 100}%`, backgroundColor: shape.color }}
            >
              {shape.label}
            </span>
          )
        })}
    </div>
  )
}
