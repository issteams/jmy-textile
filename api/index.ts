import { handleBusinessApi } from './_lib/business-handler.js'
import syncClaim from './sync/claim.js'
import syncInvite from './sync/invite.js'
import syncPull from './sync/pull.js'
import syncPush from './sync/push.js'
import syncStatus from './sync/status.js'

export default async function handler(req: any, res: any) {
  const raw = req.query?.path
  const path = '/' + (Array.isArray(raw) ? raw.join('/') : String(raw || ''))
  if (path === '/sync/claim') return syncClaim(req, res)
  if (path === '/sync/invite') return syncInvite(req, res)
  if (path === '/sync/pull') return syncPull(req, res)
  if (path === '/sync/push') return syncPush(req, res)
  if (path === '/sync/status') return syncStatus(req, res)
  return handleBusinessApi(req, res, path)
}
