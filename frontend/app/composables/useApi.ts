// Small wrapper around $fetch: same-origin calls (cookie sent automatically), friendly errors,
// and a redirect to the sign-in page when the session has expired.
export function apiError(e: any): string {
  return e?.data?.detail ? (typeof e.data.detail === 'string' ? e.data.detail : JSON.stringify(e.data.detail))
    : (e?.message || 'Something went wrong')
}

export async function api<T = any>(url: string, opts: any = {}): Promise<T> {
  try {
    return await $fetch<T>(url, { credentials: 'same-origin', ...opts })
  } catch (e: any) {
    if (e?.status === 401 && !url.includes('/auth/login')) {
      useState('user').value = null
      await navigateTo('/login')
    }
    throw e
  }
}

export type Me = { username: string; role: 'ops' | 'supervisor' | 'admin'; display_name?: string }

export const useUser = () => useState<Me | null>('user', () => null)

// Demo mode: masked data on screen (tokens instead of names) for screenshots and the video.
export const useDemo = () => useState<boolean>('demo', () => {
  if (import.meta.client) { try { return localStorage.getItem('demo') === '1' } catch { return false } }
  return false
})

export const CAUSE_LABEL: Record<string, string> = {
  DOC_MISMATCH: 'Document mismatch', CUSTOMS_HS_QUERY: 'Customs HS query', CUSTOMS_VALUATION_QUERY: 'Customs valuation query',
  CUSTOMS_EXAM: 'Customs examination', PERMIT_PENDING: 'Import permit pending', DUTY_UNPAID: 'Duty / tax unpaid',
  DO_NOT_RELEASED: 'Delivery order not released', VESSEL_DELAY: 'Vessel delay', PORT_CONGESTION: 'Port congestion',
  CONSIGNEE_NOT_READY: 'Consignee not ready', HAULIER_SHORTAGE: 'Haulier shortage', MISSED_CUTOFF_DOCS: 'Missed cut-off (late documents)',
  VGM_MISSING: 'VGM missing', K2_QUERY: 'K2 export query', EXPORT_PERMIT_PENDING: 'Export permit pending',
  ROLLED_BY_CARRIER: 'Rolled by carrier', EMPTY_SHORTAGE: 'Empty container shortage', NO_ISSUE: 'No issue found',
  INSUFFICIENT_EVIDENCE: 'Not enough evidence', NOT_ENOUGH_EVIDENCE: 'Not enough evidence',
  NO_HOLD_LATE_RETURN: 'No hold: late empty return', NO_HOLD_LATE_GATE_IN: 'No hold: late gate-in',
}
export const label = (c?: string | null) => (c ? (CAUSE_LABEL[c] || c.replaceAll('_', ' ').toLowerCase()) : '–')

export const STATUS_PILL: Record<string, string> = {
  'New': 'grey', 'Processing': 'grey', 'Pending review': 'warn', 'Manual reply needed': 'bad', 'Approved': 'ok',
  'Sending': 'ok', 'Sent': 'ok', 'Rejected': 'grey', 'Closed': 'grey',
}
export const fmt = (d?: string | null) => d ? new Date(d).toLocaleString('en-GB', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '–'
