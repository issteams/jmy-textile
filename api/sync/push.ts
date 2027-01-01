import { sql, requireWorkspace, send, options, bodyOf } from '../_lib/cloud.js'

const TABLES = new Set(['products','suppliers','customers','sales','purchases','expenses','movements','sale_items','purchase_items','customer_payments','audit_log'])
const UUID = /^[0-9a-f]{32}$|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export default async function handler(req: any, res: any) {
  if (req.method === 'OPTIONS') return options(req, res)
  if (req.method !== 'POST') return send(req, res, 405, { error: 'Method not allowed.' })
  try {
    const { workspace } = await requireWorkspace(req)
    if (workspace.role === 'viewer') return send(req, res, 403, { error: 'Viewer accounts cannot publish changes.' })
    const data = bodyOf(req)
    const deviceId = String(data.deviceId || '')
    const deviceName = String(data.deviceName || 'JMY device').slice(0, 100)
    const changes = Array.isArray(data.changes) ? data.changes.slice(0, 200) : []
    if (!deviceId || deviceId.length > 100) return send(req, res, 400, { error: 'Invalid device identity.' })
    for (const change of changes) {
      const table = String(change.tableName || '')
      const recordUuid = String(change.recordUuid || '')
      const eventId = String(change.eventId || '')
      const operation = String(change.operation || '')
      const baseRevision = Number(change.baseRevision || 0)
      if (!TABLES.has(table) || !UUID.test(recordUuid) || !UUID.test(eventId) || !['upsert','delete'].includes(operation) || !Number.isSafeInteger(baseRevision) || baseRevision < 0) {
        return send(req, res, 400, { error: 'A synchronization record is invalid.' })
      }
      if (operation === 'upsert' && (!change.payload || typeof change.payload !== 'object' || Array.isArray(change.payload))) {
        return send(req, res, 400, { error: 'A synchronized record has invalid data.' })
      }
    }

    let accepted: any[] = []
    let conflicts: any[] = []
    if (changes.length) {
      const batchJson = JSON.stringify(changes.map((change: any) => ({
        event_id: change.eventId,
        table_name: change.tableName,
        record_uuid: change.recordUuid,
        operation: change.operation,
        base_revision: Number(change.baseRevision || 0),
        payload: change.payload ?? null,
        device_id: String(change.deviceId || deviceId),
      })))
      const result = await sql()`
        WITH changes AS (
          SELECT * FROM jsonb_to_recordset(${batchJson}::jsonb) AS x(
            event_id uuid, table_name text, record_uuid uuid, operation text,
            base_revision bigint, payload jsonb, device_id text
          )
        ), already AS (
          SELECT e.event_id,e.table_name,e.record_uuid,e.revision,e.cursor
          FROM changes c JOIN jmy_sync_events e
            ON e.workspace_id=${workspace.id}::uuid AND e.event_id=c.event_id
        ), eligible AS (
          SELECT c.* FROM changes c
          WHERE NOT EXISTS (SELECT 1 FROM already a WHERE a.event_id=c.event_id)
            AND (
              c.base_revision=0 AND NOT EXISTS (
                SELECT 1 FROM jmy_sync_records r WHERE r.workspace_id=${workspace.id}::uuid
                  AND r.table_name=c.table_name AND r.record_uuid=c.record_uuid
              )
              OR EXISTS (
                SELECT 1 FROM jmy_sync_records r WHERE r.workspace_id=${workspace.id}::uuid
                  AND r.table_name=c.table_name AND r.record_uuid=c.record_uuid
                  AND r.revision=c.base_revision
              )
            )
        ), upserted AS (
          INSERT INTO jmy_sync_records(workspace_id,table_name,record_uuid,payload,revision,deleted,updated_by,updated_at)
          SELECT ${workspace.id}::uuid,table_name,record_uuid,payload,1,operation='delete',device_id,now()
          FROM eligible
          ON CONFLICT(workspace_id,table_name,record_uuid) DO UPDATE
            SET payload=EXCLUDED.payload, revision=jmy_sync_records.revision+1,
                deleted=EXCLUDED.deleted, updated_by=EXCLUDED.updated_by, updated_at=now()
            WHERE jmy_sync_records.revision=(
              SELECT e.base_revision FROM eligible e
              WHERE e.table_name=EXCLUDED.table_name AND e.record_uuid=EXCLUDED.record_uuid
            )
          RETURNING table_name,record_uuid,revision
        ), new_events AS (
          INSERT INTO jmy_sync_events(workspace_id,event_id,table_name,record_uuid,operation,payload,revision,device_id)
          SELECT ${workspace.id}::uuid,c.event_id,u.table_name,u.record_uuid,c.operation,c.payload,u.revision,c.device_id
          FROM upserted u JOIN eligible c USING(table_name,record_uuid)
          ORDER BY CASE c.table_name WHEN 'products' THEN 0 WHEN 'suppliers' THEN 1 WHEN 'customers' THEN 2 WHEN 'sales' THEN 3 WHEN 'purchases' THEN 4 WHEN 'expenses' THEN 5 WHEN 'movements' THEN 6 WHEN 'sale_items' THEN 7 WHEN 'purchase_items' THEN 8 WHEN 'customer_payments' THEN 9 ELSE 10 END,c.event_id
          RETURNING event_id,table_name,record_uuid,revision,cursor
        ), accepted_rows AS (
          SELECT event_id,table_name,record_uuid,revision,cursor FROM already
          UNION ALL
          SELECT event_id,table_name,record_uuid,revision,cursor FROM new_events
        ), conflict_rows AS (
          SELECT c.table_name,c.record_uuid,c.payload AS local_payload,
                 CASE WHEN r.deleted THEN NULL ELSE r.payload END AS cloud_payload,
                 COALESCE(r.revision,0) AS cloud_revision,COALESCE(r.deleted,false) AS cloud_deleted
          FROM changes c
          LEFT JOIN accepted_rows a ON a.event_id=c.event_id
          LEFT JOIN jmy_sync_records r ON r.workspace_id=${workspace.id}::uuid
            AND r.table_name=c.table_name AND r.record_uuid=c.record_uuid
          WHERE a.event_id IS NULL
        )
        SELECT jsonb_build_object(
          'accepted',COALESCE((SELECT jsonb_agg(jsonb_build_object(
            'eventId',event_id,'tableName',table_name,'recordUuid',record_uuid,
            'revision',revision,'cursor',cursor
          )) FROM accepted_rows),'[]'::jsonb),
          'conflicts',COALESCE((SELECT jsonb_agg(jsonb_build_object(
            'tableName',table_name,'recordUuid',record_uuid,'localPayload',local_payload,
            'cloudPayload',cloud_payload,'cloudRevision',cloud_revision,'cloudDeleted',cloud_deleted
          )) FROM conflict_rows),'[]'::jsonb)
        ) AS result
      `
      accepted = result[0]?.result?.accepted || []
      conflicts = result[0]?.result?.conflicts || []
    }

    await sql()`INSERT INTO jmy_sync_devices(workspace_id,device_id,device_name,last_seen_at) VALUES(${workspace.id}::uuid,${deviceId},${deviceName},now()) ON CONFLICT(workspace_id,device_id) DO UPDATE SET device_name=EXCLUDED.device_name,last_seen_at=now()`
    return send(req, res, 200, { accepted, conflicts, pushed: accepted.length })
  } catch (error: any) {
    return send(req, res, error.status || 500, { error: error.message || 'Cloud sync push failed.' })
  }
}
