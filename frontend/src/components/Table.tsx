import type { ReactNode, TdHTMLAttributes, ThHTMLAttributes } from 'react'
import { Skeleton } from './Feedback'

export function Table({ children, className = '', caption }: { children: ReactNode; className?: string; caption?: string }) {
  return (
    <div className={`relative overflow-x-auto rounded-lg border border-slate-200 bg-white ${className}`}>
      <table className="w-full border-collapse text-left text-sm">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        {children}
      </table>
    </div>
  )
}

export function THead({ children }: { children: ReactNode }) {
  return <thead className="bg-slate-50 text-xs font-semibold tracking-wide text-slate-600 uppercase">{children}</thead>
}

export function Th({ className = '', align, ...rest }: ThHTMLAttributes<HTMLTableCellElement> & { align?: 'left' | 'right' | 'center' }) {
  return <th scope="col" className={`border-b border-slate-200 px-3 py-2 font-semibold whitespace-nowrap ${align === 'right' ? 'text-right' : align === 'center' ? 'text-center' : ''} ${className}`} {...rest} />
}

export function Td({ className = '', align, ...rest }: TdHTMLAttributes<HTMLTableCellElement> & { align?: 'left' | 'right' | 'center' }) {
  return <td className={`border-b border-slate-100 px-3 py-2 align-top ${align === 'right' ? 'text-right tabular' : align === 'center' ? 'text-center' : ''} ${className}`} {...rest} />
}

export interface Column<T> {
  key: string
  header: ReactNode
  cell: (row: T) => ReactNode
  align?: 'left' | 'right' | 'center'
  className?: string
  headerClassName?: string
}

export interface DataTableProps<T> {
  columns: Column<T>[]
  rows: T[] | undefined
  rowKey: (row: T) => string
  loading?: boolean
  empty?: ReactNode
  caption?: string
  rowClassName?: (row: T) => string
  className?: string
}

/** Generic table: skeleton rows while loading, an empty state when there are no rows. */
export function DataTable<T>({ columns, rows, rowKey, loading, empty, caption, rowClassName, className }: DataTableProps<T>) {
  if (!loading && rows && rows.length === 0 && empty) return <>{empty}</>
  return (
    <Table caption={caption} className={className}>
      <THead>
        <tr>
          {columns.map((col) => (
            <Th key={col.key} align={col.align} className={col.headerClassName}>
              {col.header}
            </Th>
          ))}
        </tr>
      </THead>
      <tbody>
        {loading && !rows
          ? Array.from({ length: 5 }, (_, i) => (
              <tr key={i}>
                {columns.map((col) => (
                  <Td key={col.key}>
                    <Skeleton className="h-4 w-full max-w-40" />
                  </Td>
                ))}
              </tr>
            ))
          : (rows ?? []).map((row) => (
              <tr key={rowKey(row)} className={`hover:bg-slate-50 ${rowClassName?.(row) ?? ''}`}>
                {columns.map((col) => (
                  <Td key={col.key} align={col.align} className={col.className}>
                    {col.cell(row)}
                  </Td>
                ))}
              </tr>
            ))}
      </tbody>
    </Table>
  )
}
