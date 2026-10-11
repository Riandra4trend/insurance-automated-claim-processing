import { KeyRound, Plus, PowerOff } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useCreateWebhook, useDeleteWebhook, useWebhookDeliveries, useWebhooks } from '../../api/hooks'
import type { Webhook } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Card, CardBody, CardHeader } from '../../components/Card'
import { ConfirmDialog } from '../../components/Dialog'
import { EmptyState, ErrorState, MutationError } from '../../components/Feedback'
import { CheckboxField, Fieldset, TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { StatusBadge } from '../../components/StatusBadge'
import { DataTable } from '../../components/Table'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatDateTime } from '../../lib/format'

function randomSecret(): string {
  const bytes = new Uint8Array(24)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

/** Webhook subscriptions (HMAC-signed, retried) and the delivery log (CL-FR-90). */
export function WebhooksPage() {
  const { t, lang } = useI18n()
  const toast = useToast()
  const webhooks = useWebhooks()
  const deliveries = useWebhookDeliveries()
  const disable = useDeleteWebhook()
  const [disabling, setDisabling] = useState<Webhook | null>(null)
  const names = new Map((webhooks.data?.items ?? []).map((w) => [w.id, w.name]))

  return (
    <div className="space-y-6">
      <PageHeader title={t('wh.title')} subtitle={t('wh.subtitle')} />
      <Card labelledBy="subs-heading">
        <CardHeader id="subs-heading" title={t('wh.subscriptions')} />
        <CardBody className="space-y-5">
          {webhooks.error ? (
            <ErrorState error={webhooks.error} onRetry={() => webhooks.refetch()} />
          ) : (
            <DataTable
              caption={t('wh.subscriptions')}
              rows={webhooks.data?.items}
              loading={webhooks.isLoading}
              rowKey={(w) => w.id}
              empty={<EmptyState title={t('wh.empty')} />}
              columns={[
                {
                  key: 'name',
                  header: t('wh.name'),
                  cell: (w) => (
                    <div>
                      <p className="font-medium">{w.name}</p>
                      <p className="font-mono text-xs break-all text-slate-500">{w.url}</p>
                    </div>
                  ),
                },
                {
                  key: 'events',
                  header: t('wh.events'),
                  cell: (w) => (
                    <span className="flex flex-wrap gap-1">
                      {w.events.map((e) => (
                        <Badge key={e} tone="muted">
                          {e}
                        </Badge>
                      ))}
                    </span>
                  ),
                },
                { key: 'active', header: t('common.status'), cell: (w) => (w.active ? <Badge tone="pass">{t('common.active')}</Badge> : <Badge tone="muted">{t('common.inactive')}</Badge>) },
                { key: 'created', header: t('common.created'), cell: (w) => <span className="text-xs">{formatDateTime(w.created_at, lang)}</span> },
                {
                  key: 'disable',
                  header: <span className="sr-only">{t('common.actions')}</span>,
                  align: 'right',
                  cell: (w) =>
                    w.active ? (
                      <Button size="sm" icon={<PowerOff className="size-3.5" aria-hidden="true" />} onClick={() => setDisabling(w)}>
                        {t('wh.disable')}
                      </Button>
                    ) : null,
                },
              ]}
            />
          )}
          <NewWebhookForm events={webhooks.data?.events ?? []} />
        </CardBody>
      </Card>

      <Card labelledBy="deliveries-heading">
        <CardHeader id="deliveries-heading" title={t('wh.deliveries')} />
        <CardBody>
          {deliveries.error ? (
            <ErrorState error={deliveries.error} onRetry={() => deliveries.refetch()} />
          ) : (
            <DataTable
              caption={t('wh.deliveries')}
              rows={deliveries.data?.items}
              loading={deliveries.isLoading}
              rowKey={(d) => d.id}
              empty={<EmptyState title={t('wh.noDeliveries')} />}
              columns={[
                { key: 'event', header: t('wh.col.event'), cell: (d) => <span className="font-mono text-xs">{d.event}</span> },
                { key: 'sub', header: t('wh.name'), cell: (d) => names.get(d.subscription_id) ?? d.subscription_id.slice(0, 8) },
                { key: 'status', header: t('common.status'), cell: (d) => <StatusBadge kind="delivery" value={d.status} /> },
                { key: 'attempts', header: t('wh.col.attempts'), align: 'right', cell: (d) => d.attempts },
                { key: 'code', header: t('wh.col.code'), align: 'right', cell: (d) => d.last_status_code ?? '—' },
                { key: 'error', header: t('wh.col.error'), cell: (d) => <span className="block max-w-64 truncate text-xs text-fail-700" title={d.last_error ?? ''}>{d.last_error ?? '—'}</span> },
                { key: 'created', header: t('common.created'), cell: (d) => <span className="text-xs">{formatDateTime(d.created_at, lang)}</span> },
                { key: 'delivered', header: t('wh.col.delivered'), cell: (d) => <span className="text-xs">{formatDateTime(d.delivered_at, lang)}</span> },
              ]}
            />
          )}
        </CardBody>
      </Card>

      <ConfirmDialog
        open={!!disabling}
        onClose={() => setDisabling(null)}
        title={disabling ? t('wh.disableTitle', { name: disabling.name }) : ''}
        confirmLabel={t('wh.disable')}
        confirmVariant="danger"
        onConfirm={async () => {
          if (!disabling) return
          await disable.mutateAsync(disabling.id)
          toast.success(t('wh.disabled'))
        }}
      >
        {disabling ? <p>{t('wh.disableBody', { url: disabling.url })}</p> : null}
      </ConfirmDialog>
    </div>
  )
}

function NewWebhookForm({ events }: { events: string[] }) {
  const { t } = useI18n()
  const toast = useToast()
  const create = useCreateWebhook()
  const [name, setName] = useState('')
  const [url, setUrl] = useState('https://')
  const [secret, setSecret] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [touched, setTouched] = useState(false)
  const errors = {
    name: name.trim().length < 2 ? t('common.fieldRequired') : null,
    url: !/^https?:\/\/.+/.test(url.trim()) ? 'http(s)://…' : null,
    secret: secret.length < 16 ? t('wh.secretHint') : null,
    events: selected.length === 0 ? t('wh.eventsRequired') : null,
  }
  const valid = Object.values(errors).every((e) => !e)
  const toggle = (event: string, on: boolean) => setSelected((list) => (on ? [...list, event] : list.filter((e) => e !== event)))

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setTouched(true)
    if (!valid) return
    try {
      await create.mutateAsync({ name: name.trim(), url: url.trim(), secret, events: selected, active: true })
      toast.success(t('wh.created'))
      setName('')
      setUrl('https://')
      setSecret('')
      setSelected([])
      setTouched(false)
    } catch {
      /* MutationError */
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-lg border border-slate-200 p-4" noValidate>
      <h3 className="text-sm font-semibold text-slate-900">{t('wh.new')}</h3>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <TextField label={t('wh.name')} value={name} onChange={(e) => setName(e.target.value)} required error={touched ? errors.name : null} />
        <TextField label={t('wh.url')} type="url" value={url} onChange={(e) => setUrl(e.target.value)} required error={touched ? errors.url : null} />
      </div>
      <div className="flex items-end gap-2">
        <TextField label={t('wh.secret')} value={secret} onChange={(e) => setSecret(e.target.value)} required hint={t('wh.secretHint')} error={touched ? errors.secret : null} containerClassName="flex-1" className="font-mono" />
        <Button icon={<KeyRound className="size-4" aria-hidden="true" />} onClick={() => setSecret(randomSecret())} className={touched && errors.secret ? 'mb-5' : 'mb-5'}>
          {t('wh.generate')}
        </Button>
      </div>
      <Fieldset legend={t('wh.events')}>
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          <CheckboxField label={t('wh.allEvents')} checked={selected.includes('*')} onChange={(e) => toggle('*', e.target.checked)} />
          {events.map((event) => (
            <CheckboxField key={event} label={<span className="font-mono text-xs">{event}</span>} checked={selected.includes(event)} onChange={(e) => toggle(event, e.target.checked)} />
          ))}
        </div>
        {touched && errors.events ? <p className="mt-1 text-xs font-medium text-fail-700">{errors.events}</p> : null}
      </Fieldset>
      <MutationError error={create.error} />
      <Button type="submit" variant="primary" icon={<Plus className="size-4" aria-hidden="true" />} loading={create.isPending}>
        {t('wh.new')}
      </Button>
    </form>
  )
}
