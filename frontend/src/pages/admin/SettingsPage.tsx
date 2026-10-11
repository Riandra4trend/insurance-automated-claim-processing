import { Braces, ListTree, Plus, Save, Send, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { AuthoritySettings, BusinessSettings } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button, IconButton } from '../../components/Button'
import { Card, CardBody, CardHeader } from '../../components/Card'
import { ConfirmDialog } from '../../components/Dialog'
import { ErrorState, MutationError, SkeletonCard } from '../../components/Feedback'
import { AmountField, CheckboxField, SelectField, TextareaField, TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { Tabs } from '../../components/Tabs'
import { useToast } from '../../components/Toast'
import { hasCodeLabel, humanize, useI18n } from '../../i18n'
import { prettyJson } from '../../lib/download'
import { useVersionedConfig, ValidationErrors, VersionHistory } from './configEditor'

type SettingsKey = 'authority' | 'business'

/** SETTINGS: approval authority limits and business parameters, as forms (or raw JSON), draft -> publish. */
export function SettingsPage() {
  const { t } = useI18n()
  const [key, setKey] = useState<SettingsKey>('authority')
  return (
    <>
      <PageHeader title={t('set.title')} />
      <Tabs
        idPrefix="settings"
        label={t('set.title')}
        value={key}
        onChange={setKey}
        className="mb-4"
        items={[
          { id: 'authority', label: t('set.authority') },
          { id: 'business', label: t('set.business') },
        ]}
      />
      <div role="tabpanel" id={`settings-panel-${key}`} aria-labelledby={`settings-tab-${key}`}>
        <SettingsEditor key={key} settingsKey={key} />
      </div>
    </>
  )
}

function SettingsEditor({ settingsKey }: { settingsKey: SettingsKey }) {
  const { t } = useI18n()
  const toast = useToast()
  const cfg = useVersionedConfig<Record<string, unknown>>('SETTINGS', settingsKey)
  const loaded = cfg.version.data
  const [content, setContent] = useState<Record<string, unknown> | null>(null)
  const [baseline, setBaseline] = useState('')
  const [jsonMode, setJsonMode] = useState(false)
  const [jsonText, setJsonText] = useState('')
  const [jsonError, setJsonError] = useState<string | null>(null)
  const [notes, setNotes] = useState('')
  const [publishOpen, setPublishOpen] = useState(false)
  const loadedId = useRef<string | null>(null)

  useEffect(() => {
    if (!loaded || loadedId.current === loaded.id) return
    loadedId.current = loaded.id
    const copy = structuredClone(loaded.content)
    setContent(copy)
    setBaseline(JSON.stringify(copy))
    setJsonText(prettyJson(copy))
    setJsonError(null)
    cfg.publish.reset()
  }, [loaded])

  if (cfg.versions.isLoading || (cfg.version.isLoading && !loaded)) return <SkeletonCard rows={6} />
  if (cfg.version.error) return <ErrorState error={cfg.version.error} onRetry={() => cfg.version.refetch()} />
  if (!loaded || !content) return null

  const dirty = JSON.stringify(content) !== baseline

  function toggleJson() {
    if (!content) return
    if (!jsonMode) {
      setJsonText(prettyJson(content))
      setJsonMode(true)
      return
    }
    try {
      const parsed = JSON.parse(jsonText) as unknown
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) throw new Error('object expected')
      setContent(parsed as Record<string, unknown>)
      setJsonError(null)
      setJsonMode(false)
    } catch (e) {
      setJsonError(t('set.jsonInvalid', { error: e instanceof Error ? e.message : String(e) }))
    }
  }

  async function saveDraft() {
    let next = content
    if (jsonMode) {
      try {
        next = JSON.parse(jsonText) as Record<string, unknown>
      } catch (e) {
        setJsonError(t('set.jsonInvalid', { error: e instanceof Error ? e.message : String(e) }))
        return
      }
    }
    if (!next) return
    try {
      const created = await cfg.createDraft.mutateAsync({ content: next, notes: notes.trim() || undefined })
      setNotes('')
      loadedId.current = null
      cfg.select(created.version)
      toast.success(t('re.draftSaved', { v: created.version }))
    } catch {
      /* MutationError */
    }
  }

  const jsonDirty = jsonMode && jsonText !== prettyJson(content)
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">{t('common.version', { v: loaded.version })}</span>
          <StatusBadge kind="config" value={loaded.status} />
          {dirty || jsonDirty ? <Badge tone="warn">{t('re.unsaved')}</Badge> : null}
        </div>
        <Button size="sm" icon={jsonMode ? <ListTree className="size-4" aria-hidden="true" /> : <Braces className="size-4" aria-hidden="true" />} onClick={toggleJson}>
          {jsonMode ? t('set.formMode') : t('set.jsonMode')}
        </Button>
      </div>

      <Card>
        <CardBody>
          {jsonMode ? (
            <TextareaField label={settingsKey} value={jsonText} onChange={(e) => setJsonText(e.target.value)} rows={18} spellCheck={false} className="font-mono text-xs" error={jsonError} />
          ) : settingsKey === 'authority' ? (
            <AuthorityForm value={content as AuthoritySettings} onChange={(v) => setContent(v as unknown as Record<string, unknown>)} />
          ) : (
            <BusinessForm value={content as BusinessSettings} onChange={setContent} />
          )}
        </CardBody>
      </Card>

      <Card>
        <CardBody className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <TextField label={t('re.versionNotes')} value={notes} onChange={(e) => setNotes(e.target.value)} optional containerClassName="min-w-60 flex-1" maxLength={2000} />
            <Button variant="primary" icon={<Save className="size-4" aria-hidden="true" />} onClick={saveDraft} loading={cfg.createDraft.isPending} disabled={!dirty && !jsonDirty}>
              {t('re.saveDraft')}
            </Button>
            <Button variant="success" icon={<Send className="size-4" aria-hidden="true" />} onClick={() => setPublishOpen(true)} disabled={dirty || jsonDirty || loaded.status === 'PUBLISHED'}>
              {t('re.publish')}
            </Button>
          </div>
          {dirty || jsonDirty ? <p className="text-xs text-warn-700">{t('re.dirty')}</p> : null}
          <MutationError error={cfg.createDraft.error} />
          <ValidationErrors error={cfg.publish.error} />
          {loaded.test_report?.errors?.length ? <ValidationErrors report={loaded.test_report} /> : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t('re.history')} level={3} />
        <CardBody>
          <VersionHistory items={cfg.items} current={cfg.current} onLoad={(v) => cfg.select(v)} />
        </CardBody>
      </Card>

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
            /* listed on the page */
          }
        }}
      >
        <p>{t('re.publishBody')}</p>
      </ConfirmDialog>
    </div>
  )
}

function AuthorityForm({ value, onChange }: { value: AuthoritySettings; onChange: (value: AuthoritySettings) => void }) {
  const { t, c } = useI18n()
  const limits = value.limits ?? { officer: null, supervisor: null, committee: null }
  const setLimit = (role: 'officer' | 'supervisor' | 'committee', amount: number | null) => onChange({ ...value, limits: { ...limits, [role]: amount } })
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">{value.description || t('set.authorityHint')}</p>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <AmountField label={t('set.limit.officer')} value={limits.officer ?? null} onValueChange={(v) => setLimit('officer', v)} required />
        <AmountField label={t('set.limit.supervisor')} value={limits.supervisor ?? null} onValueChange={(v) => setLimit('supervisor', v)} required />
        <div className="space-y-2">
          <AmountField label={t('set.limit.committee')} value={limits.committee ?? null} onValueChange={(v) => setLimit('committee', v)} disabled={limits.committee === null} />
          <CheckboxField label={t('set.unlimited')} checked={limits.committee === null} onChange={(e) => setLimit('committee', e.target.checked ? null : (limits.supervisor ?? 0) * 2)} />
        </div>
      </div>
      <SelectField
        label={t('set.declineRole')}
        value={value.decline_requires_role ?? 'supervisor'}
        onChange={(e) => onChange({ ...value, decline_requires_role: e.target.value })}
        options={['supervisor', 'committee'].map((r) => ({ value: r, label: c('role', r) }))}
        containerClassName="max-w-xs"
      />
    </div>
  )
}

function BusinessForm({ value, onChange }: { value: BusinessSettings; onChange: (value: Record<string, unknown>) => void }) {
  const { t, c } = useI18n()
  const [newDate, setNewDate] = useState('')
  const set = (key: string, v: unknown) => onChange({ ...value, [key]: v })
  const label = (key: string) => (hasCodeLabel('businessSetting', key) ? c('businessSetting', key) : humanize(key))
  const entries = Object.entries(value).filter(([k]) => k !== 'holidays' && k !== 'description')
  const holidays = Array.isArray(value.holidays) ? (value.holidays as string[]) : null

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {entries.map(([key, v]) => {
          if (typeof v === 'boolean') return <CheckboxField key={key} label={label(key)} hint={key} checked={v} onChange={(e) => set(key, e.target.checked)} containerClassName="pt-6" />
          if (typeof v === 'number')
            return <TextField key={key} label={label(key)} hint={key} type="number" step="any" value={String(v)} onChange={(e) => set(key, e.target.value === '' ? 0 : Number(e.target.value))} />
          if (Array.isArray(v) && v.every((x) => typeof x === 'number'))
            return (
              <TextField
                key={key}
                label={label(key)}
                hint={`${key} · ${t('set.listHint')}`}
                value={v.join(', ')}
                onChange={(e) =>
                  set(
                    key,
                    e.target.value
                      .split(',')
                      .map((s) => s.trim())
                      .filter(Boolean)
                      .map(Number)
                      .filter((n) => Number.isFinite(n)),
                  )
                }
              />
            )
          if (typeof v === 'string') return <TextField key={key} label={label(key)} hint={key} value={v} onChange={(e) => set(key, e.target.value)} />
          return <JsonValueField key={key} label={label(key)} name={key} value={v} onChange={(next) => set(key, next)} />
        })}
      </div>
      {holidays ? (
        <fieldset>
          <legend className="form-label">{t('set.holidays')}</legend>
          <ul className="flex flex-wrap gap-1.5">
            {[...holidays].sort().map((date) => (
              <li key={date} className="inline-flex items-center gap-1 rounded-full bg-slate-100 py-0.5 pr-1 pl-2.5 font-mono text-xs text-slate-800">
                {date}
                <IconButton label={t('set.removeHoliday', { date })} icon={<X className="size-3" aria-hidden="true" />} className="!h-5 !w-5" onClick={() => set('holidays', holidays.filter((d) => d !== date))} />
              </li>
            ))}
          </ul>
          <div className="mt-2 flex items-end gap-2">
            <TextField label={t('set.addHoliday')} type="date" value={newDate} onChange={(e) => setNewDate(e.target.value)} containerClassName="w-48" />
            <Button
              icon={<Plus className="size-4" aria-hidden="true" />}
              disabled={!newDate || holidays.includes(newDate)}
              onClick={() => {
                set('holidays', [...holidays, newDate].sort())
                setNewDate('')
              }}
            >
              {t('common.add')}
            </Button>
          </div>
        </fieldset>
      ) : null}
    </div>
  )
}

function JsonValueField({ label, name, value, onChange }: { label: string; name: string; value: unknown; onChange: (value: unknown) => void }) {
  const { t } = useI18n()
  const [text, setText] = useState(() => prettyJson(value))
  const [error, setError] = useState<string | null>(null)
  return (
    <TextareaField
      label={label}
      hint={name}
      value={text}
      rows={3}
      className="font-mono text-xs"
      error={error}
      onChange={(e) => {
        setText(e.target.value)
        try {
          onChange(JSON.parse(e.target.value))
          setError(null)
        } catch (err) {
          setError(t('set.jsonInvalid', { error: err instanceof Error ? err.message : String(err) }))
        }
      }}
    />
  )
}
