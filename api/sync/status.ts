import { sql, userFromRequest, workspaceForUser, send, options } from '../_lib/cloud.js'

export default async function handler(req: any, res: any) {
  if (req.method === 'OPTIONS') return options(req, res)
  if (req.method !== 'GET') return send(req, res, 405, { error: 'Method not allowed.' })
  try {
    const user = await userFromRequest(req)
    const workspace = await workspaceForUser(user.id)
    if (!workspace) {
      const rows = await sql()`
        SELECT (SELECT COUNT(*)::int FROM jmy_workspace_members m JOIN jmy_workspaces w ON w.id=m.workspace_id WHERE w.slug='jmy-textile') AS members,
               (SELECT name FROM jmy_workspaces WHERE slug='jmy-textile' LIMIT 1) AS name
      `
      return send(req, res, 200, { isMember: false, needsClaim: Number(rows[0]?.members || 0) === 0, workspaceName: rows[0]?.name || 'JMY Textile' })
    }
    const rows = await sql()`
      SELECT
        (SELECT COUNT(*)::int FROM jmy_sync_records WHERE workspace_id=${workspace.id}::uuid AND NOT deleted) AS records,
        (SELECT COALESCE(MAX(cursor),0)::bigint FROM jmy_sync_events WHERE workspace_id=${workspace.id}::uuid) AS latest_cursor
    `
    return send(req, res, 200, { isMember: true, role: workspace.role, workspaceId: workspace.id, workspaceName: workspace.name, records: Number(rows[0]?.records || 0), latestCursor: Number(rows[0]?.latest_cursor || 0) })
  } catch (error: any) {
    return send(req, res, error.status || 500, { error: error.message || 'Could not read cloud sync status.' })
  }
}
