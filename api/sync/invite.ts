import { bodyOf, options, requireWorkspace, send, sql } from '../_lib/cloud.js'

export default async function handler(req: any, res: any) {
  if (req.method === 'OPTIONS') return options(req, res)
  if (req.method !== 'POST') return send(req, res, 405, { error: 'Method not allowed.' })
  try {
    const { workspace } = await requireWorkspace(req)
    if (workspace.role !== 'owner') return send(req, res, 403, { error: 'Only the workspace owner can invite viewers.' })
    const email = String(bodyOf(req).email || '').trim().toLowerCase()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return send(req, res, 400, { error: 'Enter a valid email address.' })
    const users = await sql()`SELECT id FROM neon_auth."user" WHERE lower(email)=${email} AND COALESCE(banned,false)=false LIMIT 1`
    if (!users.length) return send(req, res, 404, { error: 'That person must create a JMY Textile account first. Ask them to sign up, then invite this email.' })
    const userId = String(users[0].id)
    const added = await sql()`
      INSERT INTO jmy_workspace_members(workspace_id,user_id,email,role)
      VALUES(${workspace.id}::uuid,${userId},${email},'viewer')
      ON CONFLICT(workspace_id,user_id) DO NOTHING
      RETURNING user_id
    `
    if (!added.length) return send(req, res, 409, { error: 'This account already has access to the workspace.' })
    return send(req, res, 200, { status: 'invited', email, role: 'viewer' })
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Could not invite this viewer.'
    const status = Number((error as any)?.status) || (/sign in|session|authentication|unauthorized/i.test(message) ? 401 : 500)
    return send(req, res, status, { error: message })
  }
}

