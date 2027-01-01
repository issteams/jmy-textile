import { timingSafeEqual } from 'node:crypto'
import { sql, userFromRequest, workspaceForUser, send, options, bodyOf } from '../_lib/cloud.js'

export default async function handler(req: any, res: any) {
  if (req.method === 'OPTIONS') return options(req, res)
  if (req.method !== 'POST') return send(req, res, 405, { error: 'Method not allowed.' })
  try {
    const user = await userFromRequest(req)
    const existing = await workspaceForUser(user.id)
    if (existing) return send(req, res, 200, { claimed: true, workspace: existing.name, role: existing.role })
    const code = String(bodyOf(req).setupCode || '')
    const expected = String(process.env.JMY_SETUP_CODE || '')
    const a = Buffer.from(code)
    const b = Buffer.from(expected)
    if (!expected || a.length !== b.length || !timingSafeEqual(a, b)) return send(req, res, 403, { error: 'The workspace setup code is invalid.' })
    const workspaces = await sql()`SELECT id, name FROM jmy_workspaces WHERE slug='jmy-textile' LIMIT 1`
    if (!workspaces[0]) return send(req, res, 503, { error: 'JMY Textile workspace is not initialized.' })
    const members = await sql()`SELECT COUNT(*)::int AS count FROM jmy_workspace_members WHERE workspace_id=${workspaces[0].id}::uuid`
    if (Number(members[0]?.count || 0) > 0) return send(req, res, 409, { error: 'The workspace has already been claimed. Ask its owner to add your account.' })
    const claimed = await sql()`INSERT INTO jmy_workspace_members(workspace_id,user_id,email,role) VALUES(${workspaces[0].id}::uuid,${user.id},${user.email},'owner') ON CONFLICT DO NOTHING RETURNING user_id`
    if (!claimed.length) return send(req, res, 409, { error: 'The workspace has just been claimed. Ask its owner to add your account.' })
    return send(req, res, 200, { claimed: true, workspace: workspaces[0].name, role: 'owner' })
  } catch (error: any) {
    return send(req, res, error.status || 500, { error: error.message || 'Workspace claim failed.' })
  }
}
