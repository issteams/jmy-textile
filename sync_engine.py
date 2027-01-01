"""Offline-first, record-level synchronization for JMY Textile OS."""
from __future__ import annotations
import json
import uuid
from typing import Any

TABLES = (
    'products', 'suppliers', 'customers', 'sales', 'purchases', 'expenses',
    'movements', 'sale_items', 'purchase_items', 'customer_payments', 'audit_log',
)
ORDER = {name: index for index, name in enumerate(TABLES)}
FK_MAP = {
    'sales': {'customer_id': ('customers', 'customer_sync_uuid')},
    'purchases': {'supplier_id': ('suppliers', 'supplier_sync_uuid')},
    'movements': {'product_id': ('products', 'product_sync_uuid')},
    'sale_items': {'sale_id': ('sales', 'sale_sync_uuid'), 'product_id': ('products', 'product_sync_uuid')},
    'purchase_items': {'purchase_id': ('purchases', 'purchase_sync_uuid'), 'product_id': ('products', 'product_sync_uuid')},
    'customer_payments': {'customer_id': ('customers', 'customer_sync_uuid'), 'sale_id': ('sales', 'sale_sync_uuid')},
}
AUDIT_TRIGGERS = {
    'audit_product_insert': "CREATE TRIGGER audit_product_insert AFTER INSERT ON products WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('created','product',NEW.id,'Product added: '||NEW.name); END",
    'audit_customer_insert': "CREATE TRIGGER audit_customer_insert AFTER INSERT ON customers WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('created','customer',NEW.id,'Customer registered: '||NEW.name); END",
    'audit_supplier_insert': "CREATE TRIGGER audit_supplier_insert AFTER INSERT ON suppliers WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('created','supplier',NEW.id,'Supplier registered: '||NEW.name); END",
    'audit_sale_insert': "CREATE TRIGGER audit_sale_insert AFTER INSERT ON sales WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('recorded','sale',NEW.id,'Sale '||NEW.receipt_no||' · '||NEW.total); END",
    'audit_purchase_insert': "CREATE TRIGGER audit_purchase_insert AFTER INSERT ON purchases WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('recorded','purchase',NEW.id,'Purchase '||NEW.reference||' · '||NEW.total); END",
    'audit_expense_insert': "CREATE TRIGGER audit_expense_insert AFTER INSERT ON expenses WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('recorded','expense',NEW.id,'Expense: '||NEW.category||' · '||NEW.amount); END",
    'audit_payment_insert': "CREATE TRIGGER audit_payment_insert AFTER INSERT ON customer_payments WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('payment','customer payment',NEW.id,'Customer payment · '||NEW.amount); END",
    'audit_sale_payment': "CREATE TRIGGER audit_sale_payment AFTER UPDATE OF paid,balance ON sales WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' AND (OLD.paid<>NEW.paid OR OLD.balance<>NEW.balance) BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('updated','sale',NEW.id,'Payment updated · paid '||NEW.paid||' · balance '||NEW.balance); END",
    'audit_movement_insert': "CREATE TRIGGER audit_movement_insert AFTER INSERT ON movements WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0' BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('stock movement',NEW.type,NEW.id,'Product #'||NEW.product_id||' · quantity '||NEW.quantity||' · '||NEW.note); END",
}


def _uuid_expr() -> str:
    return "lower(hex(randomblob(16)))"


def initialize_sync(connect) -> None:
    with connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sync_state(table_name TEXT NOT NULL,record_uuid TEXT NOT NULL,server_revision INTEGER NOT NULL DEFAULT 0,last_synced_at TEXT,PRIMARY KEY(table_name,record_uuid));
        CREATE TABLE IF NOT EXISTS sync_outbox(table_name TEXT NOT NULL,record_uuid TEXT NOT NULL,operation TEXT NOT NULL CHECK(operation IN ('upsert','delete')),event_id TEXT NOT NULL,changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(table_name,record_uuid));
        CREATE TABLE IF NOT EXISTS sync_conflicts(table_name TEXT NOT NULL,record_uuid TEXT NOT NULL,local_payload TEXT,cloud_payload TEXT,cloud_revision INTEGER NOT NULL,updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(table_name,record_uuid));
        ''')
        c.execute("INSERT OR IGNORE INTO sync_meta(key,value) VALUES('device_id',?)", (uuid.uuid4().hex,))
        c.execute("INSERT OR IGNORE INTO sync_meta(key,value) VALUES('applying','0')")
        c.execute("INSERT OR IGNORE INTO sync_meta(key,value) VALUES('cursor','0')")
        c.execute("INSERT OR IGNORE INTO sync_meta(key,value) VALUES('last_sync_at','')")
        c.execute("INSERT OR IGNORE INTO sync_meta(key,value) VALUES('initial_backfill_complete','0')")
        for table in TABLES:
            columns = {x['name'] for x in c.execute(f'PRAGMA table_info({table})')}
            if 'sync_uuid' not in columns:
                c.execute(f'ALTER TABLE {table} ADD COLUMN sync_uuid TEXT')
            rows = c.execute(f'SELECT id FROM {table} WHERE sync_uuid IS NULL OR sync_uuid=\'\'').fetchall()
            for item in rows:
                c.execute(f'UPDATE {table} SET sync_uuid=? WHERE id=?', (uuid.uuid4().hex, item['id']))
            c.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS idx_{table}_sync_uuid ON {table}(sync_uuid)')
            c.execute(f'DROP TRIGGER IF EXISTS sync_assign_{table}')
            c.execute(f'''CREATE TRIGGER sync_assign_{table} AFTER INSERT ON {table}
                WHEN NEW.sync_uuid IS NULL OR NEW.sync_uuid=''
                BEGIN UPDATE {table} SET sync_uuid={_uuid_expr()} WHERE id=NEW.id; END''')
            for action, ref in (('insert','NEW'),('update','NEW'),('delete','OLD')):
                trigger = f'sync_outbox_{table}_{action}'
                c.execute(f'DROP TRIGGER IF EXISTS {trigger}')
                op = 'delete' if action == 'delete' else 'upsert'
                c.execute(f'''CREATE TRIGGER {trigger} AFTER {action.upper()} ON {table}
                    WHEN COALESCE((SELECT value FROM sync_meta WHERE key='applying'),'0')='0'
                    AND {ref}.sync_uuid IS NOT NULL AND {ref}.sync_uuid!=''
                    BEGIN INSERT INTO sync_outbox(table_name,record_uuid,operation,event_id,changed_at)
                    VALUES('{table}',{ref}.sync_uuid,'{op}',{_uuid_expr()},CURRENT_TIMESTAMP)
                    ON CONFLICT(table_name,record_uuid) DO UPDATE SET operation=excluded.operation,event_id=excluded.event_id,changed_at=CURRENT_TIMESTAMP; END''')
        if c.execute("SELECT value FROM sync_meta WHERE key='initial_backfill_complete'").fetchone()['value'] != '1':
            for table in TABLES:
                c.execute(f"INSERT OR IGNORE INTO sync_outbox(table_name,record_uuid,operation,event_id) SELECT '{table}',sync_uuid,'upsert',{_uuid_expr()} FROM {table} WHERE sync_uuid IS NOT NULL AND sync_uuid!=''")
            c.execute("UPDATE sync_meta SET value='1' WHERE key='initial_backfill_complete'")
        for name, statement in AUDIT_TRIGGERS.items():
            c.execute(f'DROP TRIGGER IF EXISTS {name}')
            c.execute(statement)


def _device_id(c) -> str:
    return c.execute("SELECT value FROM sync_meta WHERE key='device_id'").fetchone()['value']


def get_status(connect) -> dict[str, Any]:
    with connect() as c:
        return {
            'deviceId': _device_id(c),
            'pending': c.execute('SELECT COUNT(*) FROM sync_outbox').fetchone()[0],
            'conflicts': c.execute('SELECT COUNT(*) FROM sync_conflicts').fetchone()[0],
            'cursor': int(c.execute("SELECT value FROM sync_meta WHERE key='cursor'").fetchone()['value']),
            'lastSyncAt': c.execute("SELECT value FROM sync_meta WHERE key='last_sync_at'").fetchone()['value'] or None,
        }


def _encode_row(c, table: str, record_uuid: str) -> dict[str, Any] | None:
    item = c.execute(f'SELECT * FROM {table} WHERE sync_uuid=?', (record_uuid,)).fetchone()
    if not item:
        return None
    payload = dict(item)
    payload.pop('id', None)
    for fk, (parent, out_key) in FK_MAP.get(table, {}).items():
        local_id = payload.pop(fk, None)
        parent_uuid = None
        if local_id is not None:
            found = c.execute(f'SELECT sync_uuid FROM {parent} WHERE id=?', (local_id,)).fetchone()
            if found:
                parent_uuid = found['sync_uuid']
        payload[out_key] = parent_uuid
    return payload


def get_changes(connect, limit: int = 250) -> dict[str, Any]:
    limit = max(1, min(int(limit), 500))
    with connect() as c:
        device = _device_id(c)
        rows = c.execute('SELECT * FROM sync_outbox ORDER BY CASE table_name '+ ' '.join(f"WHEN '{t}' THEN {i}" for i,t in enumerate(TABLES)) + ' ELSE 99 END, changed_at LIMIT ?', (limit,)).fetchall()
        changes = []
        for item in rows:
            table = item['table_name']
            payload = _encode_row(c, table, item['record_uuid']) if item['operation'] == 'upsert' else None
            state = c.execute('SELECT server_revision FROM sync_state WHERE table_name=? AND record_uuid=?', (table,item['record_uuid'])).fetchone()
            changes.append({'eventId':item['event_id'],'tableName':table,'recordUuid':item['record_uuid'],'operation':item['operation'],'baseRevision':state['server_revision'] if state else 0,'payload':payload,'deviceId':device})
        return {'deviceId':device,'changes':changes,'remaining':max(0,c.execute('SELECT COUNT(*) FROM sync_outbox').fetchone()[0]-len(changes))}


def acknowledge(connect, accepted: list[dict[str, Any]]) -> dict[str, Any]:
    with connect() as c:
        for item in accepted:
            table=item.get('tableName'); record_uuid=str(item.get('recordUuid') or '').replace('-','').lower(); event_id=str(item.get('eventId') or '').replace('-','').lower(); revision=int(item.get('revision',0))
            if table not in TABLES or not record_uuid or revision < 1:
                continue
            c.execute('INSERT INTO sync_state(table_name,record_uuid,server_revision,last_synced_at) VALUES(?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(table_name,record_uuid) DO UPDATE SET server_revision=excluded.server_revision,last_synced_at=CURRENT_TIMESTAMP',(table,record_uuid,revision))
            c.execute('DELETE FROM sync_outbox WHERE table_name=? AND record_uuid=? AND event_id=?',(table,record_uuid,event_id))
    return {'acknowledged':len(accepted),'status':get_status(connect)}


def _local_id(c, table: str, sync_uuid: str | None) -> int | None:
    if not sync_uuid:
        return None
    found=c.execute(f'SELECT id FROM {table} WHERE sync_uuid=?',(sync_uuid,)).fetchone()
    if not found:
        raise ValueError(f'Missing linked {table} record during synchronization.')
    return int(found['id'])


def _apply_one(c, event: dict[str, Any]) -> None:
    table=event.get('tableName') or event.get('table_name')
    record_uuid=str(event.get('recordUuid') or event.get('record_uuid') or '').replace('-','').lower()
    operation=event.get('operation')
    if table not in TABLES or not record_uuid or operation not in ('upsert','delete'):
        raise ValueError('Unsupported synchronization event.')
    if operation == 'delete':
        c.execute(f'DELETE FROM {table} WHERE sync_uuid=?',(record_uuid,))
    else:
        payload=event.get('payload') or {}
        if isinstance(payload,str): payload=json.loads(payload)
        data=dict(payload); data['sync_uuid']=record_uuid; data.pop('id',None)
        for fk,(parent,remote_key) in FK_MAP.get(table,{}).items():
            remote_uuid=data.pop(remote_key,None)
            data[fk]=_local_id(c,parent,remote_uuid)
        allowed={x['name'] for x in c.execute(f'PRAGMA table_info({table})')} - {'id'}
        if any(key not in allowed for key in data):
            raise ValueError(f'Unsupported fields in synchronized {table} record.')
        existing=c.execute(f'SELECT id FROM {table} WHERE sync_uuid=?',(record_uuid,)).fetchone()
        columns=list(data.keys())
        if existing:
            assignments=','.join(f'{key}=?' for key in columns if key!='sync_uuid')
            values=[data[key] for key in columns if key!='sync_uuid']+[record_uuid]
            if assignments: c.execute(f'UPDATE {table} SET {assignments} WHERE sync_uuid=?',values)
        else:
            c.execute(f'INSERT INTO {table}({','.join(columns)}) VALUES({','.join('?' for _ in columns)})',[data[k] for k in columns])
    revision=int(event.get('revision') or 0)
    c.execute('INSERT INTO sync_state(table_name,record_uuid,server_revision,last_synced_at) VALUES(?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(table_name,record_uuid) DO UPDATE SET server_revision=excluded.server_revision,last_synced_at=CURRENT_TIMESTAMP',(table,record_uuid,revision))
    c.execute('DELETE FROM sync_outbox WHERE table_name=? AND record_uuid=?',(table,record_uuid))
    c.execute('DELETE FROM sync_conflicts WHERE table_name=? AND record_uuid=?',(table,record_uuid))


def apply_events(connect, events: list[dict[str, Any]], next_cursor: int | None = None) -> dict[str, Any]:
    applied=0
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        device=_device_id(c)
        c.execute("UPDATE sync_meta SET value='1' WHERE key='applying'")
        try:
            for event in events:
                table=event.get('tableName') or event.get('table_name')
                record_uuid=str(event.get('recordUuid') or event.get('record_uuid') or '').replace('-','').lower()
                if event.get('deviceId') == device or event.get('device_id') == device:
                    c.execute('INSERT INTO sync_state(table_name,record_uuid,server_revision,last_synced_at) VALUES(?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(table_name,record_uuid) DO UPDATE SET server_revision=excluded.server_revision,last_synced_at=CURRENT_TIMESTAMP',(table,record_uuid,int(event.get('revision') or 0)))
                else:
                    pending=c.execute('SELECT 1 FROM sync_outbox WHERE table_name=? AND record_uuid=?',(table,record_uuid)).fetchone()
                    if pending:
                        raise ValueError('This record has local changes that must be pushed or resolved before cloud changes can be applied.')
                    _apply_one(c,event); applied+=1
                cursor=int(event.get('cursor') or 0)
                if cursor:
                    c.execute("UPDATE sync_meta SET value=? WHERE key='cursor'",(str(max(cursor,int(c.execute("SELECT value FROM sync_meta WHERE key='cursor'").fetchone()['value'])),),))
            if next_cursor is not None:
                current=int(c.execute("SELECT value FROM sync_meta WHERE key='cursor'").fetchone()['value'])
                c.execute("UPDATE sync_meta SET value=? WHERE key='cursor'",(str(max(current,int(next_cursor))),))
            c.execute("UPDATE sync_meta SET value='0' WHERE key='applying'")
            c.execute("UPDATE sync_meta SET value=CURRENT_TIMESTAMP WHERE key='last_sync_at'")
        except Exception:
            c.rollback()
            raise
    return {'applied':applied,'status':get_status(connect)}


def store_conflicts(connect, conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    with connect() as c:
        for item in conflicts:
            table=item.get('tableName'); record_uuid=str(item.get('recordUuid') or '').replace('-','').lower()
            if table not in TABLES or not record_uuid:
                continue
            local_payload=json.dumps(item.get('localPayload'),ensure_ascii=False) if item.get('localPayload') is not None else None
            cloud_payload=json.dumps(item.get('cloudPayload'),ensure_ascii=False) if item.get('cloudPayload') is not None else None
            c.execute('INSERT INTO sync_conflicts(table_name,record_uuid,local_payload,cloud_payload,cloud_revision) VALUES(?,?,?,?,?) ON CONFLICT(table_name,record_uuid) DO UPDATE SET local_payload=excluded.local_payload,cloud_payload=excluded.cloud_payload,cloud_revision=excluded.cloud_revision,updated_at=CURRENT_TIMESTAMP',(table,record_uuid,local_payload,cloud_payload,int(item.get('cloudRevision') or 0)))
    return {'stored':len(conflicts),'status':get_status(connect)}


def list_conflicts(connect) -> list[dict[str, Any]]:
    with connect() as c:
        rows=c.execute('SELECT * FROM sync_conflicts ORDER BY updated_at').fetchall()
        return [{'tableName':r['table_name'],'recordUuid':r['record_uuid'],'localPayload':json.loads(r['local_payload']) if r['local_payload'] else None,'cloudPayload':json.loads(r['cloud_payload']) if r['cloud_payload'] else None,'cloudRevision':r['cloud_revision']} for r in rows]


def resolve_conflict(connect, table: str, record_uuid: str, choice: str) -> dict[str, Any]:
    record_uuid=str(record_uuid).replace('-','').lower()
    if table not in TABLES or choice not in ('local','cloud'):
        raise ValueError('Invalid conflict resolution.')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        conflict=c.execute('SELECT * FROM sync_conflicts WHERE table_name=? AND record_uuid=?',(table,record_uuid)).fetchone()
        if not conflict: raise ValueError('Synchronization conflict not found.')
        revision=int(conflict['cloud_revision'])
        if choice=='cloud':
            event={'tableName':table,'recordUuid':record_uuid,'operation':'upsert' if conflict['cloud_payload'] else 'delete','payload':json.loads(conflict['cloud_payload']) if conflict['cloud_payload'] else None,'revision':revision}
            c.execute("UPDATE sync_meta SET value='1' WHERE key='applying'")
            _apply_one(c,event)
            c.execute("UPDATE sync_meta SET value='0' WHERE key='applying'")
        else:
            c.execute('INSERT INTO sync_state(table_name,record_uuid,server_revision,last_synced_at) VALUES(?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(table_name,record_uuid) DO UPDATE SET server_revision=excluded.server_revision,last_synced_at=CURRENT_TIMESTAMP',(table,record_uuid,revision))
            c.execute('UPDATE sync_outbox SET event_id=?,changed_at=CURRENT_TIMESTAMP WHERE table_name=? AND record_uuid=?',(uuid.uuid4().hex,table,record_uuid))
        c.execute('DELETE FROM sync_conflicts WHERE table_name=? AND record_uuid=?',(table,record_uuid))
    return get_status(connect)
