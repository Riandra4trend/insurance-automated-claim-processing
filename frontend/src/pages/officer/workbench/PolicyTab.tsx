import { Eye, EyeOff, Lock } from 'lucide-react'
import { useState } from 'react'
import { useRevealPii } from '../../../api/hooks'
import type { Party } from '../../../api/types'
import { Badge } from '../../../components/Badge'
import { Button } from '../../../components/Button'
import { Card, CardBody, CardHeader, KeyValue } from '../../../components/Card'
import { Callout } from '../../../components/Feedback'
import { Money } from '../../../components/MoneyRange'
import { Table, Td, Th, THead } from '../../../components/Table'
import { useToast } from '../../../components/Toast'
import { useI18n } from '../../../i18n'
import { formatDate, formatDateTime } from '../../../lib/format'
import { useWorkbench } from './context'

/** Incident, policy (coverage, period, extensions, vehicles) and claimant with audited PII reveal. */
export function PolicyTab() {
  const { claim } = useWorkbench()
  const { t, c, lang } = useI18n()
  const policy = claim.policy

  return (
    <div className="space-y-4">
      <Card labelledBy="incident-heading">
        <CardHeader id="incident-heading" title={t('inc.title')} level={3} />
        <CardBody>
          <KeyValue
            items={[
              { label: t('claim.incidentDate'), value: `${formatDate(claim.incident_date, lang)}${claim.incident_time ? `, ${claim.incident_time}` : ''}` },
              { label: t('claim.peril'), value: c('peril', claim.peril) },
              { label: t('claim.incidentLocation'), value: claim.incident_location ?? '—' },
              { label: t('claim.region'), value: claim.incident_region ?? '—' },
              { label: t('claim.coordinates'), value: claim.incident_lat !== null && claim.incident_lon !== null ? `${claim.incident_lat}, ${claim.incident_lon}` : '—', hidden: claim.incident_lat === null },
              { label: t('claim.lossKind'), value: c('lossKind', claim.loss_kind) },
              { label: t('claim.thirdParty'), value: claim.third_party_involved ? t('common.yes') : t('common.no') },
              { label: t('claim.driverName'), value: claim.driver_name ?? '—' },
              { label: t('claim.workshop'), value: claim.workshop_name ?? '—' },
              { label: t('claim.channel'), value: c('channel', claim.channel) },
              { label: t('claim.submittedAt'), value: formatDateTime(claim.submitted_at, lang) },
              { label: t('claim.triagedAt'), value: formatDateTime(claim.triaged_at, lang) },
            ]}
          />
          {claim.narrative ? (
            <div className="mt-4">
              <p className="text-xs font-medium text-slate-500">{t('claim.narrative')}</p>
              <p className="mt-1 rounded-md bg-slate-50 p-3 text-sm whitespace-pre-line text-slate-800">{claim.narrative}</p>
            </div>
          ) : null}
        </CardBody>
      </Card>

      <Card labelledBy="policy-heading">
        <CardHeader
          id="policy-heading"
          title={`${t('pol.title')} ${policy?.policy_number ?? claim.policy_number ?? ''}`}
          subtitle={policy?.source ? t('pol.source', { source: policy.source, date: formatDateTime(policy.fetched_at, lang) }) : undefined}
          level={3}
        />
        <CardBody className="space-y-4">
          {!policy ? (
            <Callout tone="warn">{t('pol.none')}</Callout>
          ) : (
            <>
              <KeyValue
                items={[
                  { label: t('pol.insured'), value: `${policy.insured_name}${policy.insured_kind ? ` (${c('partyKind', policy.insured_kind)})` : ''}` },
                  { label: t('pol.coverage'), value: c('coverageType', policy.coverage_type) },
                  { label: t('common.status'), value: <Badge tone={policy.status === 'ACTIVE' ? 'pass' : 'fail'}>{c('policyStatus', policy.status)}</Badge> },
                  { label: t('pol.period'), value: `${formatDate(policy.period_start, lang)} – ${formatDate(policy.period_end, lang)}` },
                  { label: t('pol.inception'), value: formatDate(policy.original_inception_date, lang), hidden: !policy.original_inception_date },
                  { label: t('pol.sumInsured'), value: <Money value={policy.sum_insured} /> },
                  { label: t('pol.deductible'), value: <Money value={policy.deductible_amount} /> },
                  { label: t('pol.tplLimit'), value: <Money value={policy.tpl_limit} />, hidden: !policy.tpl_limit },
                  {
                    label: t('pol.extensions'),
                    value: policy.extensions.length ? (
                      <span className="flex flex-wrap gap-1">
                        {policy.extensions.map((ext) => (
                          <Badge key={ext} tone="info">
                            {c('extension', ext)}
                          </Badge>
                        ))}
                      </span>
                    ) : (
                      t('common.none')
                    ),
                  },
                ]}
              />
              {policy.endorsements?.length ? (
                <div>
                  <p className="text-xs font-medium text-slate-500">{t('pol.endorsements')}</p>
                  <ul className="mt-1 space-y-1 text-sm">
                    {policy.endorsements.map((e, i) => (
                      <li key={i} className="rounded-md bg-slate-50 px-2 py-1">
                        {formatDate(typeof e.date === 'string' ? e.date : null, lang)} · {String(e.type ?? '—')}
                        {e.from !== undefined || e.to !== undefined ? (
                          <span className="text-slate-600">
                            {' '}
                            {typeof e.from === 'number' ? <Money value={e.from} /> : String(e.from ?? '')} → {typeof e.to === 'number' ? <Money value={e.to} /> : String(e.to ?? '')}
                          </span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {policy.vehicles.length ? (
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-500">{t('pol.vehicles')}</p>
                  <Table caption={t('pol.vehicles')}>
                    <THead>
                      <tr>
                        <Th>{t('pol.col.plate')}</Th>
                        <Th>{t('pol.col.vehicle')}</Th>
                        <Th>{t('pol.col.chassis')}</Th>
                        <Th>{t('pol.col.color')}</Th>
                        <Th align="right">{t('pol.col.value')}</Th>
                      </tr>
                    </THead>
                    <tbody>
                      {policy.vehicles.map((v) => (
                        <tr key={v.id}>
                          <Td>
                            <span className="font-medium">{v.plate ?? '—'}</span>
                            {v.id === claim.vehicle_id ? (
                              <div className="mt-0.5">
                                <Badge tone="accent">{t('pol.claimVehicle')}</Badge>
                              </div>
                            ) : null}
                          </Td>
                          <Td>
                            {[v.make, v.model].filter(Boolean).join(' ')} {v.year ? `(${v.year})` : ''}
                            <div className="text-xs text-slate-500">{c('vehicleCategory', v.category)}</div>
                          </Td>
                          <Td className="font-mono text-xs">{v.chassis_number ?? '—'}</Td>
                          <Td>{v.color ?? '—'}</Td>
                          <Td align="right">
                            <Money value={v.market_value} />
                          </Td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                </div>
              ) : null}
            </>
          )}
        </CardBody>
      </Card>

      <ClaimantCard />
    </div>
  )
}

function ClaimantCard() {
  const { claim, canReview } = useWorkbench()
  const { t } = useI18n()
  const toast = useToast()
  const reveal = useRevealPii(claim.id)
  const [revealed, setRevealed] = useState<Party | null>(null)
  const party = revealed ?? claim.claimant

  async function onReveal() {
    try {
      const data = await reveal.mutateAsync()
      setRevealed(data)
    } catch (error) {
      toast.error(error)
    }
  }

  return (
    <Card labelledBy="claimant-heading">
      <CardHeader
        id="claimant-heading"
        title={t('cl.title')}
        level={3}
        actions={
          canReview && claim.claimant ? (
            revealed ? (
              <Button size="sm" icon={<EyeOff className="size-4" aria-hidden="true" />} onClick={() => setRevealed(null)}>
                {t('cl.hide')}
              </Button>
            ) : (
              <Button size="sm" icon={<Eye className="size-4" aria-hidden="true" />} onClick={onReveal} loading={reveal.isPending}>
                {t('cl.reveal')}
              </Button>
            )
          ) : null
        }
      />
      <CardBody className="space-y-3">
        {!party ? (
          <p className="text-sm text-slate-600">{t('cl.none')}</p>
        ) : (
          <>
            {revealed ? (
              <Callout tone="warn" role="status">
                {t('cl.revealed')}
              </Callout>
            ) : (
              <p className="flex items-center gap-1.5 text-xs text-slate-500">
                <Lock className="size-3.5" aria-hidden="true" />
                {t('cl.masked')} {canReview ? t('cl.revealNotice') : null}
              </p>
            )}
            <KeyValue
              items={[
                { label: t('cl.name'), value: party.name || '—' },
                { label: t('cl.nik'), value: <span className="font-mono">{party.nik ?? '—'}</span> },
                { label: t('cl.phone'), value: <span className="font-mono">{party.phone ?? '—'}</span> },
                { label: t('cl.email'), value: party.email ?? '—' },
                { label: t('cl.bank'), value: party.bank_name ?? '—' },
                { label: t('cl.account'), value: <span className="font-mono">{party.bank_account ?? '—'}</span> },
                { label: t('cl.holder'), value: party.bank_account_holder ?? '—' },
                { label: t('cl.address'), value: party.address ?? '—' },
              ]}
            />
          </>
        )}
      </CardBody>
    </Card>
  )
}
