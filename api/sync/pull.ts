import { sql, requireWorkspace, send, options } from '../_lib/cloud.js'

export default async function handler(req: any, res: any) {
  if (req.method === 'OPTIONS') return options(req, res)
  if (req.method !== 'GET') return send(req, res, 405, { error: 'Method not allowed.' })
  try {
    const { workspace } = await requireWorkspace(req)
    const cursor = Math.max(0, Number(req.query?.cursor || 0))
    const limit = Math.max(1, Math.min(500, Number(req.query?.limit || 250)))
    const rows = await sql()`
      SELECT cursor,event_id,table_name,record_uuid,operation,payload,revision,device_id,created_at
      FROM jmy_sync_events WHERE workspace_id=${workspace.id}::uuid AND cursor>${cursor}
      ORDER BY cursor ASC LIMIT ${limit}
    `
    const events = rows.map((row: any) => ({ cursor:Number(row.cursor),eventId:row.event_id,tableName:row.table_name,recordUuid:row.record_uuid,operation:row.operation,payload:row.payload,revision:Number(row.revision),deviceId:row.device_id,createdAt:row.created_at }))
    return send(req, res, 200, { events, nextCursor: events.length ? events[events.length - 1].cursor : cursor, hasMore: events.length === limit })
  } catch (error: any) {
    return send(req, res, error.status || 500, { error: error.message || 'Cloud sync pull failed.' })
  }
}
