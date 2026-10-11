import { ArrowDown, ArrowLeft, ArrowUp, Download, FlaskConical, Play, Plus, Save, Send, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useEvaluateRule } from '../../api/hooks'
import type { JdmDecisionTableContent, JdmGraph, JdmRule, RuleContent, RuleTest } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Badge } from '../../components/Badge'
import { Button, IconButton } from '../../components/Button'
import { Card, CardBody, CardHeader } from '../../components/Card'
import { ConfirmDialog } from '../../components/Dialog'
import { Callout, ErrorState, MutationError, SkeletonCard } from '../../components/Feedback'
import { SelectField, TextareaField, TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { downloadJson, prettyJson } from '../../lib/download'
import { TestReportView, useVersionedConfig, ValidationErrors, VersionHistory } from './configEditor'
import { canEditRule } from './RulesListPage'

interface WorkingCopy {
  description: string
  jdm: JdmGraph
  testsText: string
}

const serialize = (w: WorkingCopy) => JSON.stringify([w.description, w.jdm, w.testsText])

function newRuleId(): string {
  return `r${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
}

/**
 * Decision-table editor for one RULE key: an editable grid over the JDM decisionTableNode (inputs, outputs,
 * row descriptions; add / delete / move rows), the embedded tests as JSON, save draft -> run tests -> publish,
 * version history, JDM download (opens in the GoRules editor) and an evaluation playground.
 */
export function RuleEditorPage() {
  const { key } = useParams()
  const { t } = useI18n()
  const { user } = useAuth()
  const toast = useToast()
  const editable = canEditRule(user?.roles ?? [], key ?? '')
  const cfg = useVersionedConfig<RuleContent>('RULE', key)
  const loaded = cfg.version.data
  const [work, setWork] = useState<WorkingCopy | null>(null)
  const [baseline, setBaseline] = useState('')
  const [notes, setNotes] = useState('')
  const [tableNodeId, setTableNodeId] = useState<string | null>(null)
  const [publishOpen, setPublishOpen] = useState(false)
  const loadedId = useRef<string | null>(null)

  useEffect(() => {
    if (!loaded || loadedId.current === loaded.id) return
    loadedId.current = loaded.id
    const copy: WorkingCopy = {
      description: loaded.content.description ?? '',
      jdm: structuredClone(loaded.content.jdm ?? { nodes: [], edges: [] }),
      testsText: JSON.stringify(loaded.content.tests ?? [], null, 2),
    }
    setWork(copy)
    setBaseline(serialize(copy))
    setTableNodeId(copy.jdm.nodes.find((n) => n.type === 'decisionTableNode')?.id ?? null)
    cfg.test.reset()
    cfg.publish.reset()
  }, [loaded])

  const tests = useMemo<{ value: RuleTest[] | null; error: string | null }>(() => {
    if (!work) return { value: null, error: null }
    try {
      const parsed: unknown = JSON.parse(work.testsText)
      if (!Array.isArray(parsed)) return { value: null, error: t('re.testsNotArray') }
      return { value: parsed as RuleTest[], error: null }
    } catch (e) {
      return { value: null, error: t('re.testsInvalid', { error: e instanceof Error ? e.message : String(e) }) }
    }
  }, [work, t])

  if (cfg.versions.isLoading || (cfg.current && cfg.version.isLoading && !work)) {
    return <SkeletonCard rows={10} />
  }
  if (cfg.versions.error || cfg.version.error) return <ErrorState error={cfg.versions.error ?? cfg.version.error} onRetry={() => (cfg.versions.error ? cfg.versions.refetch() : cfg.version.refetch())} />
  if (!work || !loaded) return null

  const dirty = serialize(work) !== baseline
  const tableNodes = work.jdm.nodes.filter((n) => n.type === 'decisionTableNode')
  const tableNode = tableNodes.find((n) => n.id === tableNodeId) ?? tableNodes[0]
  const table = tableNode?.content as JdmDecisionTableContent | undefined

  function updateTable(fn: (table: JdmDecisionTableContent) => JdmDecisionTableContent) {
    setWork((w) => {
      if (!w || !tableNode) return w
      const nodes = w.jdm.nodes.map((n) => (n.id === tableNode.id ? { ...n, content: fn(n.content as JdmDecisionTableContent) } : n))
      return { ...w, jdm: { ...w.jdm, nodes } }
    })
  }

  const setCell = (rowIndex: number, column: string, value: string) =>
    updateTable((tb) => ({ ...tb, rules: tb.rules.map((r, i) => (i === rowIndex ? { ...r, [column]: value } : r)) }))
  const addRow = () =>
    updateTable((tb) => {
      const row: JdmRule = { _id: newRuleId(), _description: '' }
      for (const col of [...tb.inputs, ...tb.outputs]) row[col.id] = ''
      return { ...tb, rules: [...tb.rules, row] }
    })
  const deleteRow = (index: number) => updateTable((tb) => ({ ...tb, rules: tb.rules.filter((_, i) => i !== index) }))
  const moveRow = (index: number, delta: number) =>
    updateTable((tb) => {
      const target = index + delta
      if (target < 0 || target >= tb.rules.length) return tb
      const rules = [...tb.rules]
      ;[rules[index], rules[target]] = [rules[target], rules[index]]
      return { ...tb, rules }
    })

  async function saveDraft() {
    if (!work || !tests.value || !loaded) return
    try {
      const content: RuleContent = { ...loaded.content, description: work.description, jdm: work.jdm, tests: tests.value }
      const created = await cfg.createDraft.mutateAsync({ content, notes: notes.trim() || undefined })
      setNotes('')
      loadedId.current = null
      cfg.select(created.version)
      toast.success(t('re.draftSaved', { v: created.version }))
    } catch {
      /* MutationError */
    }
  }

  async function runTests() {
    if (!cfg.current) return
    try {
      await cfg.test.mutateAsync(cfg.current)
    } catch {
      /* MutationError */
    }
  }

  const report = cfg.test.data ?? loaded.test_report
  const readOnly = !editable

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('re.title', { key: key ?? '' })}
        subtitle={work.description || undefined}
        back={
          <Link to="/admin/rules" className="link inline-flex items-center gap-1 text-sm">
            <ArrowLeft className="size-4" aria-hidden="true" />
            {t('re.back')}
          </Link>
        }
        actions={
          <Button icon={<Download className="size-4" aria-hidden="true" />} onClick={() => downloadJson(work.jdm, `${key}.jdm.json`)} title={t('re.downloadHint')}>
            {t('re.downloadJdm')}
          </Button>
        }
      />

      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">{t('common.version', { v: loaded.version })}</span>
        <StatusBadge kind="config" value={loaded.status} />
        {dirty ? <Badge tone="warn">{t('re.unsaved')}</Badge> : null}
        {loaded.notes ? <span className="text-xs text-slate-500">{t('re.notes', { notes: loaded.notes })}</span> : null}
      </div>
      {readOnly ? <Callout tone="info">{t('re.readOnly')}</Callout> : null}

      <Card>
        <CardHeader title={t('re.description')} level={3} />
        <CardBody className="space-y-4">
          <TextareaField label={t('re.description')} value={work.description} onChange={(e) => setWork({ ...work, description: e.target.value })} rows={2} disabled={readOnly} />
          {tableNodes.length > 1 ? (
            <SelectField label={t('re.tableNode')} value={tableNode?.id ?? ''} onChange={(e) => setTableNodeId(e.target.value)} options={tableNodes.map((n) => ({ value: n.id, label: n.name ?? n.id }))} />
          ) : null}
          {table ? (
            <>
              <div className="flex flex-wrap items-end justify-between gap-3">
                <SelectField
                  label={t('re.hitPolicy')}
                  value={table.hitPolicy}
                  onChange={(e) => updateTable((tb) => ({ ...tb, hitPolicy: e.target.value }))}
                  options={[
                    { value: 'first', label: t('re.hit.first') },
                    { value: 'collect', label: t('re.hit.collect') },
                  ]}
                  disabled={readOnly}
                  containerClassName="w-72"
                />
                <p className="max-w-xl text-xs text-slate-500">{t('re.cellHint')}</p>
              </div>
              <DecisionGrid table={table} readOnly={readOnly} onCell={setCell} onDelete={deleteRow} onMove={moveRow} />
              {!readOnly ? (
                <Button icon={<Plus className="size-4" aria-hidden="true" />} onClick={addRow}>
                  {t('re.addRow')}
                </Button>
              ) : null}
            </>
          ) : (
            <Callout tone="warn">{t('re.noTable')}</Callout>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t('re.tests')} subtitle={t('re.testsHint')} level={3} />
        <CardBody className="space-y-2">
          <TextareaField
            label={t('re.tests')}
            value={work.testsText}
            onChange={(e) => setWork({ ...work, testsText: e.target.value })}
            rows={12}
            spellCheck={false}
            className="font-mono text-xs"
            disabled={readOnly}
            error={tests.error}
          />
        </CardBody>
      </Card>

      {!readOnly ? (
        <Card>
          <CardBody className="space-y-3">
            <div className="flex flex-wrap items-end gap-3">
              <TextField label={t('re.versionNotes')} value={notes} onChange={(e) => setNotes(e.target.value)} optional containerClassName="min-w-60 flex-1" maxLength={2000} />
              <Button variant="primary" icon={<Save className="size-4" aria-hidden="true" />} onClick={saveDraft} loading={cfg.createDraft.isPending} disabled={!!tests.error || !dirty}>
                {t('re.saveDraft')}
              </Button>
              <Button icon={<FlaskConical className="size-4" aria-hidden="true" />} onClick={runTests} loading={cfg.test.isPending} disabled={dirty}>
                {t('re.runTests')}
              </Button>
              <Button variant="success" icon={<Send className="size-4" aria-hidden="true" />} onClick={() => setPublishOpen(true)} disabled={dirty || loaded.status === 'PUBLISHED'}>
                {t('re.publish')}
              </Button>
            </div>
            {dirty ? <p className="text-xs text-warn-700">{t('re.dirty')}</p> : null}
            <MutationError error={cfg.createDraft.error ?? cfg.test.error} />
            <ValidationErrors error={cfg.publish.error} />
          </CardBody>
        </Card>
      ) : null}

      {report && (report.total !== undefined || report.errors?.length) ? (
        <Card>
          <CardHeader title={t('re.lastReport')} level={3} />
          <CardBody className="space-y-3">
            {report.errors?.length && !cfg.publish.error ? <ValidationErrors report={report} /> : null}
            <TestReportView report={report} />
          </CardBody>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title={t('re.history')} level={3} />
          <CardBody>
            <VersionHistory items={cfg.items} current={cfg.current} onLoad={(v) => cfg.select(v)} />
          </CardBody>
        </Card>
        <Playground jdm={work.jdm} sampleInput={tests.value?.[0]?.input} />
      </div>

      <ConfirmDialog
        open={publishOpen}
        onClose={() => setPublishOpen(false)}
        title={t('re.publishTitle', { v: loaded.version })}
        confirmLabel={t('re.publish')}
        confirmVariant="success"
        onConfirm={async () => {
          try {
            await cfg.publish.mutateAsync(loaded.version)
            toast.success(t('re.published', { v: loaded.version }))
          } catch {
            /* errors are listed on the page */
          }
        }}
      >
        <p>{t('re.publishBody')}</p>
      </ConfirmDialog>
    </div>
  )
}

function DecisionGrid({
  table,
  readOnly,
  onCell,
  onDelete,
  onMove,
}: {
  table: JdmDecisionTableContent
  readOnly: boolean
  onCell: (row: number, column: string, value: string) => void
  onDelete: (row: number) => void
  onMove: (row: number, delta: number) => void
}) {
  const { t } = useI18n()
  const cellClass = 'w-full min-w-32 rounded border border-slate-200 bg-white px-1.5 py-1 font-mono text-xs text-slate-900 focus:border-accent-500 disabled:bg-slate-50'
  return (
    <div className="relative max-h-[70vh] overflow-auto rounded-lg border border-slate-200">
      <table className="min-w-full border-collapse text-left text-xs">
        <caption className="sr-only">{t('re.title', { key: '' })}</caption>
        <thead className="sticky top-0 z-10">
          <tr>
            <th scope="col" className="border-b border-slate-200 bg-slate-100 px-2 py-1.5 text-slate-600">
              #
            </th>
            {table.inputs.map((col) => (
              <th key={col.id} scope="col" className="border-b border-slate-200 bg-info-50 px-2 py-1.5 align-bottom">
                <span className="block text-[10px] font-semibold tracking-wide text-info-800 uppercase">{t('re.inputs')}</span>
                <span className="block font-semibold text-slate-900">{col.name}</span>
                <span className="block font-mono text-[11px] font-normal text-slate-600">{col.field}</span>
              </th>
            ))}
            {table.outputs.map((col) => (
              <th key={col.id} scope="col" className="border-b border-slate-200 bg-pass-50 px-2 py-1.5 align-bottom">
                <span className="block text-[10px] font-semibold tracking-wide text-pass-800 uppercase">{t('re.outputs')}</span>
                <span className="block font-semibold text-slate-900">{col.name}</span>
                <span className="block font-mono text-[11px] font-normal text-slate-600">{col.field}</span>
              </th>
            ))}
            <th scope="col" className="border-b border-slate-200 bg-slate-100 px-2 py-1.5 align-bottom font-semibold text-slate-900">
              {t('re.rowDescription')}
            </th>
            {!readOnly ? (
              <th scope="col" className="border-b border-slate-200 bg-slate-100 px-2 py-1.5">
                <span className="sr-only">{t('common.actions')}</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {table.rules.map((rule, rowIndex) => (
            <tr key={rule._id} className="odd:bg-white even:bg-slate-50/60">
              <th scope="row" className="border-b border-slate-100 px-2 py-1 font-mono text-slate-500">
                {rowIndex + 1}
              </th>
              {table.inputs.map((col) => (
                <td key={col.id} className="border-b border-slate-100 px-1 py-1">
                  <input
                    className={cellClass}
                    value={rule[col.id] ?? ''}
                    onChange={(e) => onCell(rowIndex, col.id, e.target.value)}
                    disabled={readOnly}
                    spellCheck={false}
                    aria-label={t('re.cell', { row: rowIndex + 1, column: `${col.name} (${col.field})` })}
                  />
                </td>
              ))}
              {table.outputs.map((col) => (
                <td key={col.id} className="border-b border-slate-100 bg-pass-50/30 px-1 py-1">
                  <input
                    className={cellClass}
                    value={rule[col.id] ?? ''}
                    onChange={(e) => onCell(rowIndex, col.id, e.target.value)}
                    disabled={readOnly}
                    spellCheck={false}
                    aria-label={t('re.cell', { row: rowIndex + 1, column: `${col.name} (${col.field})` })}
                  />
                </td>
              ))}
              <td className="border-b border-slate-100 px-1 py-1">
                <input
                  className={`${cellClass} min-w-48 font-sans`}
                  value={rule._description ?? ''}
                  onChange={(e) => onCell(rowIndex, '_description', e.target.value)}
                  disabled={readOnly}
                  aria-label={t('re.cell', { row: rowIndex + 1, column: t('re.rowDescription') })}
                />
              </td>
              {!readOnly ? (
                <td className="border-b border-slate-100 px-1 py-1 whitespace-nowrap">
                  <IconButton label={t('re.moveUp', { n: rowIndex + 1 })} icon={<ArrowUp className="size-3.5" aria-hidden="true" />} onClick={() => onMove(rowIndex, -1)} disabled={rowIndex === 0} />
                  <IconButton label={t('re.moveDown', { n: rowIndex + 1 })} icon={<ArrowDown className="size-3.5" aria-hidden="true" />} onClick={() => onMove(rowIndex, 1)} disabled={rowIndex === table.rules.length - 1} />
                  <IconButton label={t('re.deleteRow', { n: rowIndex + 1 })} icon={<Trash2 className="size-3.5 text-fail-700" aria-hidden="true" />} onClick={() => onDelete(rowIndex)} />
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Playground({ jdm, sampleInput }: { jdm: JdmGraph; sampleInput: unknown }) {
  const { t } = useI18n()
  const evaluate = useEvaluateRule()
  const [input, setInput] = useState(() => prettyJson(sampleInput ?? {}))
  const [inputError, setInputError] = useState<string | null>(null)
  const result = evaluate.data

  async function run() {
    let parsed: unknown
    try {
      parsed = JSON.parse(input)
    } catch {
      setInputError(t('re.inputInvalid'))
      return
    }
    setInputError(null)
    try {
      await evaluate.mutateAsync({ jdm, input: parsed })
    } catch {
      /* MutationError */
    }
  }

  const first = result?.report?.results?.[0]
  return (
    <Card>
      <CardHeader title={t('re.playground')} subtitle={t('re.playgroundHint')} level={3} />
      <CardBody className="space-y-3">
        <TextareaField label={t('re.input')} value={input} onChange={(e) => setInput(e.target.value)} rows={8} spellCheck={false} className="font-mono text-xs" error={inputError} />
        <Button icon={<Play className="size-4" aria-hidden="true" />} onClick={run} loading={evaluate.isPending}>
          {t('re.evaluate')}
        </Button>
        <MutationError error={evaluate.error} />
        {result ? (
          result.errors.length ? (
            <ValidationErrors report={{ errors: result.errors }} />
          ) : (
            <div>
              <p className="mb-1 text-xs font-semibold text-slate-600 uppercase">{t('re.result')}</p>
              {first?.error ? <p className="font-mono text-xs text-fail-700">{first.error}</p> : null}
              <pre className="max-h-64 overflow-auto rounded-md bg-slate-900 p-3 font-mono text-xs text-slate-100">{prettyJson(first?.actual ?? null)}</pre>
            </div>
          )
        ) : null}
      </CardBody>
    </Card>
  )
}
