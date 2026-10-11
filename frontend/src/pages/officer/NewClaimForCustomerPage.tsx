import { ClaimWizard } from '../portal/NewClaimWizard'

/** Officer-assisted intake: the portal wizard plus claimant identity / payout fields and a synthetic-data flag. */
export function NewClaimForCustomerPage() {
  return <ClaimWizard mode="assisted" />
}
