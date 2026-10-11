import { FilePlus2, Send, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useCreateMessage, useDiscardMessage, useSendMessage } from '../../../api/hooks'
import type { Bi, ClaimMessage, MessageKind } from '../../../api/types'
import { Button } from '../../../components/Button'
import { Card, CardBody, CardHeader } from '../../../components/Card'
import { Callout, EmptyState, MutationError } from '../../../components/Feedback'
import { SelectField, TextareaField, TextField } from '../../../components/Field'
import { StatusBadge } from '../../../components/StatusBadge'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { formatDateTime } from '../../../lib/format'
import { useWorkbench } from './context'

const KINDS: MessageKind[] = ['MISSING_DOCUMENTS', 'RETAKE_REQUEST', 'STATUS_UPDATE', 'DECLINE_EXPLANATION']

/** Customer messages (CL-FR-74): drafts are always reviewed and edited (both languages) before sending. */
export function MessagesTab() {
  const { claim, canDecide, closed } = useWorkbench()
  const { t } = useI18n()
  const drafts = claim.messages.filter((m) => m.status === 'DRAFT')
  const sent = claim.messages.filter((m) => m.status === 'SENT')
  const discarded = claim.messages.filter((m) => m.status === 'DISCARDED')

  return (
    <div className="space-y-5">
      <Callout tone="info">{t('msg.reviewHint')}</Callout>
      {canDecide && !closed ? <NewDraftForm /> : null}
      {claim.messages.length === 0 ? <EmptyState title={t('msg.empty')} /> : null}
      {drafts.length ? (
        <section aria-labelledby="drafts-heading" className="space-y-3">
          <h3 id="drafts-heading" className="text-sm font-semibold text-slate-900">
            {t('msg.drafts')}
          </h3>
          {drafts.map((m) => (
            <DraftEditor key={m.id} message={m} canSend={canDecide} />
          ))}
        </section>
      ) : null}
      {sent.length ? (
        <section aria-labelledby="sent-heading" className="space-y-3">
          <h3 id="sent-heading" className="text-sm font-semibold text-slate-900">
            {t('msg.sentList')}
          </h3>
          {sent.map((m) => (
            <SentMessage key={m.id} message={m} />
          ))}
        </section>
      ) : null}
      {discarded.length ? (
        <details className="rounded-lg border border-slate-200 bg-white p-3">
          <summary className="cursor-pointer text-sm font-medium text-slate-700">
            {t('msg.discardedList')} ({discarded.length})
          </summary>
          <div className="mt-3 space-y-3">
            {discarded.map((m) => (
              <SentMessage key={m.id} message={m} />
            ))}
          </div>
        </details>
      ) : null}
    </div>
  )
}

function NewDraftForm() {
  const { claim } = useWorkbench()
  const { t, c } = useI18n()
  const toast = useToast()
  const create = useCreateMessage(claim.id)
  const [kind, setKind] = useState<MessageKind>('MISSING_DOCUMENTS')
  const [note, setNote] = useState('')

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    try {
      await create.mutateAsync({ kind, note: note.trim() || undefined })
      toast.success(t('msg.created'))
      setNote('')
    } catch {
      /* MutationError */
    }
  }

  return (
    <Card labelledBy="new-draft-heading">
      <CardHeader id="new-draft-heading" title={t('msg.new')} level={3} />
      <CardBody>
        <form onSubmit={onSubmit} className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <SelectField label={t('msg.kind')} value={kind} onChange={(e) => setKind(e.target.value as MessageKind)} options={KINDS.map((k) => ({ value: k, label: c('messageKind', k) }))} />
            <TextField label={t('msg.noteLabel')} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} />
          </div>
          <MutationError error={create.error} />
          <Button type="submit" icon={<FilePlus2 className="size-4" aria-hidden="true" />} loading={create.isPending}>
            {t('msg.create')}
          </Button>
        </form>
      </CardBody>
    </Card>
  )
}

function DraftEditor({ message, canSend }: { message: ClaimMessage; canSend: boolean }) {
  const { claim } = useWorkbench()
  const { t, c, lang } = useI18n()
  const toast = useToast()
  const send = useSendMessage(claim.id)
  const discard = useDiscardMessage(claim.id)
  const [subject, setSubject] = useState<Bi>(message.subject)
  const [body, setBody] = useState<Bi>(message.body)
  const busy = send.isPending || discard.isPending

  return (
    <article className="space-y-3 rounded-lg border border-warn-200 bg-white p-4" aria-label={c('messageKind', message.kind)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{c('messageKind', message.kind)}</span>
          <StatusBadge kind="message" value={message.status ?? 'DRAFT'} />
        </div>
        <span className="text-xs text-slate-500">
          {message.source ? t('msg.source', { source: message.source }) : null} · {formatDateTime(message.created_at, lang)}
        </span>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {(['id', 'en'] as const).map((code) => (
          <div key={code} className="space-y-2" lang={code}>
            <TextField label={t('msg.subject', { lang: t(code === 'id' ? 'lang.id' : 'lang.en') })} value={subject[code]} onChange={(e) => setSubject((s) => ({ ...s, [code]: e.target.value }))} disabled={!canSend} />
            <TextareaField label={t('msg.body', { lang: t(code === 'id' ? 'lang.id' : 'lang.en') })} value={body[code]} onChange={(e) => setBody((b) => ({ ...b, [code]: e.target.value }))} rows={8} disabled={!canSend} />
          </div>
        ))}
      </div>
      <MutationError error={send.error ?? discard.error} />
      {canSend ? (
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            icon={<Trash2 className="size-4" aria-hidden="true" />}
            disabled={busy}
            loading={discard.isPending}
            onClick={async () => {
              try {
                await discard.mutateAsync(message.id)
                toast.success(t('msg.discarded'))
              } catch {
                /* MutationError */
              }
            }}
          >
            {t('msg.discard')}
          </Button>
          <Button
            variant="primary"
            icon={<Send className="size-4" aria-hidden="true" />}
            disabled={busy || !subject.id.trim() || !body.id.trim()}
            loading={send.isPending}
            onClick={async () => {
              try {
                await send.mutateAsync({ messageId: message.id, subject, body })
                toast.success(t('msg.sent'))
              } catch {
                /* MutationError */
              }
            }}
          >
            {t('msg.send')}
          </Button>
        </div>
      ) : null}
    </article>
  )
}

function SentMessage({ message }: { message: ClaimMessage }) {
  const { t, c, L, lang } = useI18n()
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{c('messageKind', message.kind)}</span>
          <StatusBadge kind="message" value={message.status ?? 'SENT'} />
        </div>
        {message.sent_at ? <span className="text-xs text-slate-500">{t('msg.sentAt', { date: formatDateTime(message.sent_at, lang) })}</span> : null}
      </div>
      <p className="mt-2 text-sm font-semibold text-slate-900">{L(message.subject)}</p>
      <p className="mt-1 text-sm whitespace-pre-line text-slate-700">{L(message.body)}</p>
    </article>
  )
}
