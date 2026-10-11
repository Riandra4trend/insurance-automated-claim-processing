import { MapPinOff } from 'lucide-react'
import { useAuth } from '../auth/AuthContext'
import { landingPath } from '../auth/roles'
import { ButtonLink } from '../components/Button'
import { EmptyState } from '../components/Feedback'
import { PageContainer } from '../components/Layout'
import { useI18n } from '../i18n'
import { useDocumentTitle } from '../lib/hooks'

export function NotFoundPage() {
  const { t } = useI18n()
  const { user } = useAuth()
  useDocumentTitle(t('notFound.title'), t('app.name'))
  return (
    <PageContainer width="narrow">
      <EmptyState icon={<MapPinOff />} title={t('notFound.title')} action={<ButtonLink to={landingPath(user)}>{t('notFound.home')}</ButtonLink>}>
        {t('notFound.body')}
      </EmptyState>
    </PageContainer>
  )
}
