import { Pencil, UserPlus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useCreateUser, useUpdateUser, useUsers } from '../../api/hooks'
import { ALL_ROLES, type AdminUser, type Role, type UserPatchInput } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button, IconButton } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { EmptyState, ErrorState, MutationError } from '../../components/Feedback'
import { AmountField, CheckboxField, Fieldset, SelectField, TextField } from '../../components/Field'
import { PageHeader } from '../../components/Layout'
import { Money } from '../../components/MoneyRange'
import { DataTable } from '../../components/Table'
import { useToast } from '../../components/Toast'
import { useI18n } from '../../i18n'
import { formatDateTime } from '../../lib/format'

/** Users, roles and approval authority (personal limit capped by the role ceiling). */
export function UsersPage() {
  const { t, c, lang } = useI18n()
  const [role, setRole] = useState('')
  const users = useUsers(role || undefined)
  const [editing, setEditing] = useState<AdminUser | 'new' | null>(null)
  const decider = (u: AdminUser) => u.roles.some((r) => r === 'officer' || r === 'supervisor' || r === 'committee')

  return (
    <>
      <PageHeader
        title={t('users.title')}
        actions={
          <Button variant="primary" icon={<UserPlus className="size-4" aria-hidden="true" />} onClick={() => setEditing('new')}>
            {t('users.new')}
          </Button>
        }
      />
      <SelectField
        label={t('users.filterRole')}
        value={role}
        onChange={(e) => setRole(e.target.value)}
        options={ALL_ROLES.map((r) => ({ value: r, label: c('role', r) }))}
        placeholder={t('common.all')}
        containerClassName="mb-4 max-w-xs"
      />
      {users.error ? (
        <ErrorState error={users.error} onRetry={() => users.refetch()} />
      ) : (
        <DataTable
          caption={t('users.title')}
          rows={users.data?.items}
          loading={users.isLoading}
          rowKey={(u) => u.id}
          empty={<EmptyState title={t('common.empty')} />}
          rowClassName={(u) => (u.active ? '' : 'text-slate-400')}
          columns={[
            {
              key: 'user',
              header: t('users.col.username'),
              cell: (u) => (
                <div>
                  <p className="font-medium text-slate-900">{u.full_name}</p>
                  <p className="font-mono text-xs text-slate-500">{u.username}</p>
                </div>
              ),
            },
            {
              key: 'roles',
              header: t('users.col.roles'),
              cell: (u) => (
                <span className="flex flex-wrap gap-1">
                  {u.roles.map((r) => (
                    <Badge key={r} tone={r === 'admin' ? 'accent' : 'neutral'}>
                      {c('role', r)}
                    </Badge>
                  ))}
                </span>
              ),
            },
            {
              key: 'authority',
              header: t('users.col.authority'),
              align: 'right',
              cell: (u) =>
                !decider(u) ? (
                  <span className="text-slate-400">—</span>
                ) : u.effective_authority === null ? (
                  <Badge tone="info">{t('users.unlimited')}</Badge>
                ) : (
                  <span>
                    <Money value={u.effective_authority} />
                    {u.authority_limit !== null ? <span className="block text-xs text-slate-500">{t('users.personalLimit')}</span> : null}
                  </span>
                ),
            },
            { key: 'branch', header: t('users.branch'), cell: (u) => u.branch ?? '—' },
            { key: 'active', header: t('common.status'), cell: (u) => (u.active ? <Badge tone="pass">{t('common.active')}</Badge> : <Badge tone="muted">{t('common.inactive')}</Badge>) },
            { key: 'login', header: t('users.col.lastLogin'), cell: (u) => <span className="text-xs">{formatDateTime(u.last_login_at, lang)}</span> },
            {
              key: 'edit',
              header: <span className="sr-only">{t('common.actions')}</span>,
              align: 'right',
              cell: (u) => <IconButton label={t('users.edit', { name: u.username })} icon={<Pencil className="size-4" aria-hidden="true" />} onClick={() => setEditing(u)} />,
            },
          ]}
        />
      )}
      <Dialog open={editing !== null} onClose={() => setEditing(null)} title={editing === 'new' ? t('users.new') : editing ? t('users.edit', { name: editing.username }) : ''} size="lg">
        {editing ? <UserForm user={editing === 'new' ? null : editing} onDone={() => setEditing(null)} /> : null}
      </Dialog>
    </>
  )
}

function UserForm({ user, onDone }: { user: AdminUser | null; onDone: () => void }) {
  const { t, c } = useI18n()
  const toast = useToast()
  const create = useCreateUser()
  const update = useUpdateUser()
  const [username, setUsername] = useState(user?.username ?? '')
  const [fullName, setFullName] = useState(user?.full_name ?? '')
  const [roles, setRoles] = useState<Role[]>(user?.roles ?? [])
  const [password, setPassword] = useState('')
  const [limit, setLimit] = useState<number | null>(user?.authority_limit ?? null)
  const [branch, setBranch] = useState(user?.branch ?? '')
  const [region, setRegion] = useState(user?.region ?? '')
  const [email, setEmail] = useState(user?.email ?? '')
  const [maxOpen, setMaxOpen] = useState(String(user?.max_open_claims ?? 40))
  const [active, setActive] = useState(user?.active ?? true)
  const [touched, setTouched] = useState(false)
  const pending = create.isPending || update.isPending

  const errors = {
    username: !user && !/^[a-zA-Z0-9._-]{3,60}$/.test(username) ? t('register.usernameHint') : null,
    fullName: fullName.trim().length < 2 ? t('common.fieldRequired') : null,
    roles: roles.length === 0 ? t('users.rolesRequired') : null,
    password: password && password.length < 8 ? t('register.passwordHint') : null,
    maxOpen: !(Number(maxOpen) >= 1 && Number(maxOpen) <= 500) ? '1–500' : null,
  }
  const valid = Object.values(errors).every((e) => !e)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (!valid) return
    try {
      if (!user) {
        await create.mutateAsync({
          username: username.trim(),
          full_name: fullName.trim(),
          roles,
          password: password || undefined,
          authority_limit: limit,
          branch: branch.trim() || null,
          region: region.trim() || null,
          email: email.trim() || null,
          max_open_claims: Number(maxOpen),
          active,
        })
        toast.success(t('users.created'))
      } else {
        const patch: UserPatchInput = { full_name: fullName.trim(), roles, branch: branch.trim() || null, max_open_claims: Number(maxOpen), active }
        if (password) patch.password = password
        if (limit !== null) patch.authority_limit = limit
        else if (user.authority_limit !== null) patch.clear_authority_limit = true
        await update.mutateAsync({ userId: user.id, patch })
        toast.success(t('users.saved'))
      }
      onDone()
    } catch {
      /* MutationError */
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <TextField label={t('users.col.username')} value={username} onChange={(e) => setUsername(e.target.value)} disabled={!!user} required error={touched ? errors.username : null} autoCapitalize="none" spellCheck={false} />
        <TextField label={t('common.name')} value={fullName} onChange={(e) => setFullName(e.target.value)} required error={touched ? errors.fullName : null} />
      </div>
      <Fieldset legend={t('users.col.roles')}>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {ALL_ROLES.map((r) => (
            <CheckboxField
              key={r}
              label={c('role', r)}
              checked={roles.includes(r)}
              onChange={(e) => setRoles((list) => (e.target.checked ? [...list, r] : list.filter((x) => x !== r)))}
            />
          ))}
        </div>
        {touched && errors.roles ? <p className="mt-1 text-xs font-medium text-fail-700">{errors.roles}</p> : null}
      </Fieldset>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <TextField
          label={t('users.password')}
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint={user ? t('users.passwordEditHint') : t('users.passwordNewHint')}
          error={touched ? errors.password : null}
          optional
        />
        <AmountField label={t('users.personalLimit')} value={limit} onValueChange={setLimit} hint={t('users.personalLimitHint')} optional />
        <TextField label={t('users.branch')} value={branch} onChange={(e) => setBranch(e.target.value)} optional />
        <TextField label={t('users.maxOpen')} type="number" min={1} max={500} value={maxOpen} onChange={(e) => setMaxOpen(e.target.value)} error={touched ? errors.maxOpen : null} />
        {!user ? (
          <>
            <TextField label={t('users.region')} value={region} onChange={(e) => setRegion(e.target.value)} optional />
            <TextField label={t('users.email')} type="email" value={email} onChange={(e) => setEmail(e.target.value)} optional />
          </>
        ) : null}
      </div>
      <CheckboxField label={t('common.active')} checked={active} onChange={(e) => setActive(e.target.checked)} />
      <MutationError error={create.error ?? update.error} />
      <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
        <Button onClick={onDone} disabled={pending}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary" loading={pending}>
          {t('common.save')}
        </Button>
      </div>
    </form>
  )
}
