#!/usr/bin/env python3
"""JMY Textile local-first SQLite API. Runs on the shop computer."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import sqlite3, json, os, re, urllib.parse, mimetypes, time, urllib.request, urllib.error
from sync_engine import initialize_sync, get_status as sync_status, get_changes as sync_changes, acknowledge as sync_acknowledge, apply_events as sync_apply_events, store_conflicts as sync_store_conflicts, list_conflicts as sync_list_conflicts, resolve_conflict as sync_resolve_conflict
ROOT=Path(__file__).resolve().parent
if os.environ.get('JMY_DATA_DIR'):
    DATA=Path(os.environ['JMY_DATA_DIR']).expanduser()
elif os.name=='nt':
    DATA=Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'AppData'/'Local')))/'JMYTextile'
else:
    DATA=Path.home()/'.local'/'share'/'jmy-textile'
DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/'jmy-textile.sqlite3'
CCTV_DIR=DATA/'cctv-recordings'
CCTV_DIR.mkdir(parents=True,exist_ok=True)
def connect():
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL'); return c
with connect() as c:
    c.executescript('''CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,phone TEXT NOT NULL DEFAULT '',email TEXT NOT NULL DEFAULT '',address TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY AUTOINCREMENT,category TEXT NOT NULL,description TEXT NOT NULL,amount REAL NOT NULL CHECK(amount>0),payment_method TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS customer_payments(id INTEGER PRIMARY KEY AUTOINCREMENT,customer_id INTEGER NOT NULL REFERENCES customers(id),sale_id INTEGER NOT NULL REFERENCES sales(id),amount REAL NOT NULL CHECK(amount>0),payment_method TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT,action TEXT NOT NULL,entity_type TEXT NOT NULL,entity_id INTEGER,description TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,phone TEXT NOT NULL DEFAULT '',email TEXT NOT NULL DEFAULT '',address TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY AUTOINCREMENT,reference TEXT NOT NULL UNIQUE,supplier_id INTEGER REFERENCES suppliers(id),supplier_name TEXT NOT NULL,payment_method TEXT NOT NULL,total REAL NOT NULL,notes TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS purchase_items(id INTEGER PRIMARY KEY AUTOINCREMENT,purchase_id INTEGER NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,product_id INTEGER NOT NULL REFERENCES products(id),product_name TEXT NOT NULL,quantity REAL NOT NULL,unit_cost REAL NOT NULL,line_total REAL NOT NULL); CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY AUTOINCREMENT,receipt_no TEXT NOT NULL UNIQUE,customer_name TEXT NOT NULL DEFAULT 'Walk-in customer',payment_method TEXT NOT NULL,total REAL NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS sale_items(id INTEGER PRIMARY KEY AUTOINCREMENT,sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,product_id INTEGER NOT NULL REFERENCES products(id),product_name TEXT NOT NULL,quantity REAL NOT NULL,unit_price REAL NOT NULL,line_total REAL NOT NULL); CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,category TEXT NOT NULL,sku TEXT NOT NULL UNIQUE,qty REAL NOT NULL DEFAULT 0,unit TEXT NOT NULL,price REAL NOT NULL DEFAULT 0,reorder_level REAL NOT NULL DEFAULT 5,image_url TEXT,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY AUTOINCREMENT,product_id INTEGER NOT NULL REFERENCES products(id),type TEXT NOT NULL CHECK(type IN ('opening','purchase','sale','adjustment')),quantity REAL NOT NULL CHECK(quantity>0),unit_cost REAL NOT NULL DEFAULT 0,note TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); CREATE INDEX IF NOT EXISTS movements_product_idx ON movements(product_id); CREATE INDEX IF NOT EXISTS movements_date_idx ON movements(created_at);''')
    product_cols=[x['name'] for x in c.execute('PRAGMA table_info(products)')]
    if 'image_url' not in product_cols: c.execute('ALTER TABLE products ADD COLUMN image_url TEXT')
    cols=[x['name'] for x in c.execute('PRAGMA table_info(sales)')]
    if 'customer_id' not in cols: c.execute('ALTER TABLE sales ADD COLUMN customer_id INTEGER REFERENCES customers(id)')
    if 'paid' not in cols: c.execute('ALTER TABLE sales ADD COLUMN paid REAL NOT NULL DEFAULT 0')
    if 'balance' not in cols: c.execute('ALTER TABLE sales ADD COLUMN balance REAL NOT NULL DEFAULT 0')
    if 'status' not in cols: c.execute("ALTER TABLE sales ADD COLUMN status TEXT NOT NULL DEFAULT 'paid'")
    c.execute("UPDATE sales SET paid=total,balance=0,status='paid' WHERE paid=0 AND balance=0 AND status='paid'")
    c.executescript('''
    CREATE TRIGGER IF NOT EXISTS audit_product_insert AFTER INSERT ON products BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('created','product',NEW.id,'Product added: '||NEW.name); END;
    CREATE TRIGGER IF NOT EXISTS audit_customer_insert AFTER INSERT ON customers BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('created','customer',NEW.id,'Customer registered: '||NEW.name); END;
    CREATE TRIGGER IF NOT EXISTS audit_supplier_insert AFTER INSERT ON suppliers BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('created','supplier',NEW.id,'Supplier registered: '||NEW.name); END;
    CREATE TRIGGER IF NOT EXISTS audit_sale_insert AFTER INSERT ON sales BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('recorded','sale',NEW.id,'Sale '||NEW.receipt_no||' · '||NEW.total); END;
    CREATE TRIGGER IF NOT EXISTS audit_purchase_insert AFTER INSERT ON purchases BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('recorded','purchase',NEW.id,'Purchase '||NEW.reference||' · '||NEW.total); END;
    CREATE TRIGGER IF NOT EXISTS audit_expense_insert AFTER INSERT ON expenses BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('recorded','expense',NEW.id,'Expense: '||NEW.category||' · '||NEW.amount); END;
    CREATE TRIGGER IF NOT EXISTS audit_payment_insert AFTER INSERT ON customer_payments BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('payment','customer payment',NEW.id,'Customer payment · '||NEW.amount); END;
    CREATE TRIGGER IF NOT EXISTS audit_sale_payment AFTER UPDATE OF paid,balance ON sales WHEN OLD.paid<>NEW.paid OR OLD.balance<>NEW.balance BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('updated','sale',NEW.id,'Payment updated · paid '||NEW.paid||' · balance '||NEW.balance); END;
    CREATE TRIGGER IF NOT EXISTS audit_movement_insert AFTER INSERT ON movements BEGIN INSERT INTO audit_log(action,entity_type,entity_id,description) VALUES('stock movement',NEW.type,NEW.id,'Product #'||NEW.product_id||' · quantity '||NEW.quantity||' · '||NEW.note); END;
    ''')
initialize_sync(connect)
def row(r):
    d=dict(r); d['createdAt']=d.pop('created_at',None); d['reorderLevel']=d.pop('reorder_level',None); d['imageUrl']=d.pop('image_url',None); d['productId']=d.pop('product_id',None); d['unitCost']=d.pop('unit_cost',None); return d
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,status,obj):
        data=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(data))); self.send_header('X-Content-Type-Options','nosniff')
        origin=self.headers.get('Origin','')
        if origin in ('http://localhost:5173','http://127.0.0.1:5173','http://localhost:4173','http://127.0.0.1:4173'):
            self.send_header('Access-Control-Allow-Origin',origin); self.send_header('Vary','Origin')
        self.send_header('Access-Control-Allow-Headers','Content-Type, Authorization, X-Recording-Extension'); self.send_header('Access-Control-Allow-Methods','GET,POST,DELETE,OPTIONS'); self.end_headers(); self.wfile.write(data)
    def body(self): return json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or b'{}')
    def do_OPTIONS(self): self.send(204,{})
    def do_DELETE(self):
        if self.path.startswith('/api/cctv/recordings/'):
            name=urllib.parse.unquote(self.path.split('/api/cctv/recordings/',1)[1].split('?',1)[0]); f=(CCTV_DIR/name).resolve()
            if f.parent!=CCTV_DIR.resolve() or not f.is_file(): return self.send(404,{'error':'Recording not found'})
            f.unlink(); return self.send(200,{'deleted':True})
        return self.send(404,{'error':'Not found'})
    def do_GET(self):
        sync_path=urllib.parse.urlsplit(self.path).path
        if sync_path=='/api/sync/status': return self.send(200,sync_status(connect))
        if sync_path=='/api/sync/changes':
            query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            return self.send(200,sync_changes(connect,int(query.get('limit',['250'])[0])))
        if sync_path=='/api/sync/conflicts': return self.send(200,sync_list_conflicts(connect))
        if self.path=='/api/assistant/status':
            model=os.environ.get('JMY_OLLAMA_MODEL','qwen2.5-coder:1.5b')
            try:
                with urllib.request.urlopen('http://127.0.0.1:11434/api/tags',timeout=3) as response: tags=json.loads(response.read().decode()).get('models',[])
                installed=any(x.get('name')==model for x in tags)
                return self.send(200,{'provider':'ollama','model':model,'installed':installed,'localOnly':True})
            except Exception:
                return self.send(200,{'provider':'ollama','model':model,'installed':False,'localOnly':True})
        if self.path=='/api/cctv/recordings':
            files=[]
            for f in sorted(CCTV_DIR.glob('*'),key=lambda x:x.stat().st_mtime,reverse=True):
                if f.is_file(): files.append({'name':f.name,'size':f.stat().st_size,'createdAt':time.strftime('%Y-%m-%dT%H:%M:%S',time.localtime(f.stat().st_mtime)),'url':'/api/cctv/recordings/'+urllib.parse.quote(f.name)})
            return self.send(200,files)
        if self.path.startswith('/api/cctv/recordings/'):
            name=urllib.parse.unquote(self.path.split('/api/cctv/recordings/',1)[1].split('?',1)[0]); f=(CCTV_DIR/name).resolve()
            if f.parent!=CCTV_DIR.resolve() or not f.is_file(): return self.send(404,{'error':'Recording not found'})
            size=f.stat().st_size; start=0; end=size-1; status=200
            range_header=self.headers.get('Range','')
            if range_header:
                match=re.fullmatch(r'bytes=(\d*)-(\d*)',range_header.strip())
                if not match or size==0:
                    self.send_response(416); self.send_header('Content-Range',f'bytes */{size}'); self.end_headers(); return
                first,last=match.groups()
                if first:
                    start=int(first); end=int(last) if last else size-1
                else:
                    suffix=int(last or 0); start=max(0,size-suffix); end=size-1
                if start>=size or end<start:
                    self.send_response(416); self.send_header('Content-Range',f'bytes */{size}'); self.end_headers(); return
                end=min(end,size-1); status=206
            self.send_response(status); self.send_header('Content-Type',mimetypes.guess_type(f.name)[0] or 'application/octet-stream'); self.send_header('Content-Length',str(end-start+1)); self.send_header('Accept-Ranges','bytes'); self.send_header('X-Content-Type-Options','nosniff')
            if status==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            origin=self.headers.get('Origin','')
            if origin in ('http://localhost:5173','http://127.0.0.1:5173','http://localhost:4173','http://127.0.0.1:4173'): self.send_header('Access-Control-Allow-Origin',origin); self.send_header('Vary','Origin')
            self.end_headers()
            with f.open('rb') as source:
                source.seek(start); remaining=end-start+1
                while remaining:
                    chunk=source.read(min(1024*1024,remaining))
                    if not chunk: break
                    self.wfile.write(chunk); remaining-=len(chunk)
            return
        try:
            with connect() as c:
                if self.path=='/api/customers': return self.send(200,[dict(r) for r in c.execute('SELECT c.*,COUNT(s.id) AS sales_count,COALESCE(SUM(s.total),0) AS total_spent,COALESCE(SUM(s.balance),0) AS balance FROM customers c LEFT JOIN sales s ON s.customer_id=c.id GROUP BY c.id ORDER BY c.name COLLATE NOCASE')])
                if self.path=='/api/expenses': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM expenses ORDER BY id DESC LIMIT 500')])
                if self.path=='/api/customer-payments': return self.send(200,[dict(r) for r in c.execute('SELECT cp.*,c.name AS customer_name,s.receipt_no FROM customer_payments cp JOIN customers c ON c.id=cp.customer_id JOIN sales s ON s.id=cp.sale_id ORDER BY cp.id DESC LIMIT 500')])
                if self.path=='/api/activity': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM audit_log ORDER BY id DESC LIMIT 500')])
                if self.path=='/api/backup/export':
                    tables=('products','movements','suppliers','purchases','purchase_items','customers','sales','sale_items','expenses','customer_payments','audit_log'); payload={'schemaVersion':2,'exportedAt':time.strftime('%Y-%m-%dT%H:%M:%S'),'tables':{}}
                    for table in tables: payload['tables'][table]=[dict(x) for x in c.execute('SELECT * FROM '+table)]
                    payload['note']='CCTV video files are stored separately in the local cctv-recordings folder.'; return self.send(200,payload)
                if self.path=='/api/intelligence':
                    low=[dict(r) for r in c.execute('SELECT id,name,sku,qty,unit,reorder_level AS reorderLevel FROM products WHERE qty<=reorder_level ORDER BY qty ASC,name COLLATE NOCASE')]
                    top=[dict(r) for r in c.execute('SELECT si.product_id AS productId,si.product_name AS productName,SUM(si.quantity) AS unitsSold,SUM(si.line_total) AS revenue FROM sale_items si GROUP BY si.product_id,si.product_name ORDER BY revenue DESC LIMIT 10')]
                    slow=[dict(r) for r in c.execute("SELECT p.id,p.name,p.sku,p.qty,p.unit,p.reorder_level AS reorderLevel,COALESCE(SUM(CASE WHEN s.created_at>=datetime('now','-30 days') THEN si.quantity ELSE 0 END),0) AS soldLast30,MAX(s.created_at) AS lastSold FROM products p LEFT JOIN sale_items si ON si.product_id=p.id LEFT JOIN sales s ON s.id=si.sale_id GROUP BY p.id ORDER BY soldLast30 ASC,p.qty DESC LIMIT 12")]
                    best=[dict(r) for r in c.execute("SELECT c.id,c.name,c.phone,COUNT(s.id) AS orders,COALESCE(SUM(s.total),0) AS revenue,COALESCE(SUM(s.balance),0) AS balance FROM customers c LEFT JOIN sales s ON s.customer_id=c.id GROUP BY c.id ORDER BY revenue DESC LIMIT 10")]
                    daily=[dict(r) for r in c.execute("SELECT date(created_at,'localtime') AS day,COUNT(*) AS orders,COALESCE(SUM(total),0) AS revenue FROM sales WHERE date(created_at,'localtime')>=date('now','localtime','-13 days') GROUP BY date(created_at) ORDER BY day")]
                    return self.send(200,{'lowStock':low,'topProducts':top,'slowMoving':slow,'topCustomers':best,'dailySales':daily,'productCount':c.execute('SELECT COUNT(*) FROM products').fetchone()[0],'stockUnits':c.execute('SELECT COALESCE(SUM(qty),0) FROM products').fetchone()[0]})
                if self.path=='/api/reports':
                    sales=c.execute("SELECT COUNT(*) AS count,COALESCE(SUM(total),0) AS revenue,COALESCE(SUM(CASE WHEN customer_id IS NULL THEN paid ELSE 0 END),0) AS collected,COALESCE(SUM(balance),0) AS receivables FROM sales WHERE date(created_at,'localtime')=date('now','localtime')").fetchone(); sales=dict(sales); sales['collected']=sales['collected']+c.execute("SELECT COALESCE(SUM(amount),0) FROM customer_payments WHERE date(created_at,'localtime')=date('now','localtime')").fetchone()[0]; purchases=c.execute("SELECT COALESCE(SUM(total),0) FROM purchases WHERE date(created_at,'localtime')=date('now','localtime')").fetchone()[0]; expenses=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date(created_at,'localtime')=date('now','localtime')").fetchone()[0]; month=c.execute("SELECT COALESCE(SUM(total),0) FROM sales WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]; expmonth=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]; monthcollected=c.execute("SELECT COALESCE(SUM(CASE WHEN customer_id IS NULL THEN paid ELSE 0 END),0) FROM sales WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]+c.execute("SELECT COALESCE(SUM(amount),0) FROM customer_payments WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]; return self.send(200,{'today':sales,'todayPurchases':purchases,'todayExpenses':expenses,'monthRevenue':month,'monthCollected':monthcollected,'monthExpenses':expmonth,'recentExpenses':[dict(r) for r in c.execute('SELECT * FROM expenses ORDER BY id DESC LIMIT 10')],'monthly': [dict(r) for r in c.execute("SELECT strftime('%Y-%m',created_at,'localtime') AS month, SUM(total) AS revenue FROM sales GROUP BY month ORDER BY month DESC LIMIT 6")]})
                if self.path=='/api/health': return self.send(200,{'status':'ok','database':'sqlite','path':str(DB)})
                if self.path=='/api/products': return self.send(200,[row(r) for r in c.execute('SELECT * FROM products ORDER BY name COLLATE NOCASE')])
                if self.path=='/api/movements': return self.send(200,[row(r) for r in c.execute('SELECT * FROM movements ORDER BY id DESC LIMIT 500')])
                if self.path=='/api/suppliers': return self.send(200,[dict(r) for r in c.execute('SELECT * FROM suppliers ORDER BY name COLLATE NOCASE')])
                if self.path=='/api/purchases':
                    purchases=[]
                    for purchase in c.execute('SELECT * FROM purchases ORDER BY id DESC LIMIT 300'):
                        d=dict(purchase); d['items']=[dict(x) for x in c.execute('SELECT product_id AS productId,product_name AS productName,quantity,unit_cost AS unitCost,line_total AS lineTotal FROM purchase_items WHERE purchase_id=?',(purchase['id'],))]; purchases.append(d)
                    return self.send(200,purchases)
                if self.path=='/api/sales':
                    sales=[]
                    for sale in c.execute('SELECT * FROM sales ORDER BY id DESC LIMIT 300'):
                        d=dict(sale); d['items']=[dict(x) for x in c.execute('SELECT product_id AS productId,product_name AS productName,quantity,unit_price AS unitPrice,line_total AS lineTotal FROM sale_items WHERE sale_id=?',(sale['id'],))]; sales.append(d)
                    return self.send(200,sales)
            if self.path.startswith('/api/'):
                return self.send(404,{'error':'Not found'})
            return self.serve_frontend()
        except Exception as e: self.send(500,{'error':str(e)})
    def serve_frontend(self):
        root=(ROOT/'dist').resolve()
        requested=urllib.parse.unquote(self.path.split('?',1)[0]).lstrip('/')
        target=(root/requested).resolve() if requested else (root/'index.html')
        if root not in target.parents and target!=root:
            return self.send(403,{'error':'Invalid path'})
        if not target.is_file():
            target=root/'index.html'
        if not target.is_file():
            return self.send(503,{'error':'Frontend files are missing. Build the app with npm run build first.'})
        body=target.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type',mimetypes.guess_type(target.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-cache' if target.name=='index.html' else 'public, max-age=3600')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        sync_path=urllib.parse.urlsplit(self.path).path
        if sync_path=='/api/sync/ack':
            try: return self.send(200,sync_acknowledge(connect,self.body().get('accepted',[])))
            except Exception as e: return self.send(400,{'error':str(e)})
        if sync_path=='/api/sync/apply':
            try:
                data=self.body(); return self.send(200,sync_apply_events(connect,data.get('events',[]),data.get('nextCursor')))
            except (ValueError,KeyError,TypeError,sqlite3.IntegrityError) as e: return self.send(409,{'error':str(e)})
        if sync_path=='/api/sync/conflicts':
            try: return self.send(200,sync_store_conflicts(connect,self.body().get('conflicts',[])))
            except Exception as e: return self.send(400,{'error':str(e)})
        if sync_path=='/api/sync/resolve':
            try:
                data=self.body(); return self.send(200,{'status':sync_resolve_conflict(connect,str(data.get('tableName','')),str(data.get('recordUuid','')),str(data.get('choice','')))})
            except (ValueError,KeyError,TypeError,sqlite3.IntegrityError) as e: return self.send(409,{'error':str(e)})
        if self.path=='/api/assistant/chat':
            try:
                data=self.body(); question=str(data.get('question','')).strip()
                if not question: return self.send(400,{'error':'Enter a question.'})
                model=os.environ.get('JMY_OLLAMA_MODEL','qwen2.5-coder:1.5b')
                with connect() as c:
                    products=[dict(x) for x in c.execute('SELECT name,category,sku,qty,unit,price,reorder_level AS reorderLevel FROM products ORDER BY name COLLATE NOCASE LIMIT 100')]
                    low=[x for x in products if x['qty']<=x['reorderLevel']]
                    sales=c.execute("SELECT COUNT(*) AS orders,COALESCE(SUM(total),0) AS revenue,COALESCE(SUM(CASE WHEN customer_id IS NULL THEN paid ELSE 0 END),0) AS collected,COALESCE(SUM(balance),0) AS receivables FROM sales WHERE date(created_at,'localtime')=date('now','localtime')").fetchone()
                    sales_month=c.execute("SELECT COALESCE(SUM(total),0) FROM sales WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]
                    collected_month=c.execute("SELECT COALESCE(SUM(CASE WHEN customer_id IS NULL THEN paid ELSE 0 END),0) FROM sales WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]+c.execute("SELECT COALESCE(SUM(amount),0) FROM customer_payments WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]
                    expenses_month=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE strftime('%Y-%m',created_at,'localtime')=strftime('%Y-%m','now','localtime')").fetchone()[0]
                    outstanding=c.execute('SELECT COALESCE(SUM(balance),0) FROM sales').fetchone()[0]
                    top=[dict(x) for x in c.execute('SELECT product_name AS name,SUM(quantity) AS units,SUM(line_total) AS revenue FROM sale_items GROUP BY product_name ORDER BY revenue DESC LIMIT 8')]
                    context={'todaySales':dict(sales),'monthSalesRevenue':sales_month,'monthCollected':collected_month,'monthExpenses':expenses_month,'allOutstandingBalances':outstanding,'customerCount':c.execute('SELECT COUNT(*) FROM customers').fetchone()[0],'productCount':len(products),'stockUnits':sum(x['qty'] for x in products),'lowStockProducts':low,'topProducts':top,'products':products[:60]}
                messages=[{'role':'system','content':'You are the private, local JMY Textile shop assistant. Use only the supplied current shop data. Answer clearly and concisely. Never invent figures or records. Distinguish sales revenue from money collected and outstanding balances. Do not claim profit: cost of goods sold may be incomplete. You cannot modify records; explain the relevant screen if the user wants an action. The supplied data is private and stays on this computer.'},{'role':'user','content':'Current shop data (JSON): '+json.dumps(context,ensure_ascii=False)+'\n\nQuestion: '+question}]
                payload=json.dumps({'model':model,'stream':False,'messages':messages,'options':{'temperature':0.2,'num_predict':320}}).encode()
                request=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=payload,headers={'Content-Type':'application/json'},method='POST')
                with urllib.request.urlopen(request,timeout=55) as response: result=json.loads(response.read().decode())
                answer=str(result.get('message',{}).get('content','')).strip()
                if not answer: return self.send(502,{'error':'The local model returned an empty answer.'})
                return self.send(200,{'answer':answer,'model':model,'provider':'ollama','localOnly':True})
            except urllib.error.HTTPError as e:
                detail=e.read().decode(errors='replace')[:500]
                return self.send(503,{'error':'The local AI runtime could not answer. '+detail})
            except Exception as e:
                return self.send(503,{'error':'The local AI runtime is unavailable: '+str(e)})
        if self.path.startswith('/api/cctv/recordings'):
            try:
                raw=self.rfile.read(int(self.headers.get('Content-Length',0)))
                if not raw: return self.send(400,{'error':'Recording is empty.'})
                if len(raw)>1024*1024*1024: return self.send(413,{'error':'Recording exceeds the 1 GB per-file limit.'})
                ext=self.headers.get('X-Recording-Extension','webm').lower().lstrip('.')
                if ext not in ('webm','mp4','ogg'): ext='webm'
                stamp=time.strftime('%Y%m%d-%H%M%S'); name='JMY-CCTV-'+stamp+'-'+str(int(time.time()*1000)%100000)+'.'+ext
                (CCTV_DIR/name).write_bytes(raw)
                return self.send(201,{'name':name,'size':len(raw),'createdAt':time.strftime('%Y-%m-%dT%H:%M:%S'),'url':'/api/cctv/recordings/'+urllib.parse.quote(name)})
            except Exception as e: return self.send(500,{'error':str(e)})
        try:
            data=self.body()
            with connect() as c:
                if self.path=='/api/customers':
                    name=str(data.get('name','')).strip()
                    if not name: return self.send(400,{'error':'Customer name is required.'})
                    cur=c.execute('INSERT INTO customers(name,phone,email,address,notes) VALUES(?,?,?,?,?)',(name,str(data.get('phone','')).strip(),str(data.get('email','')).strip(),str(data.get('address','')).strip(),str(data.get('notes','')).strip())); return self.send(201,dict(c.execute('SELECT * FROM customers WHERE id=?',(cur.lastrowid,)).fetchone()))
                if self.path=='/api/expenses':
                    category=str(data.get('category','')).strip(); description=str(data.get('description','')).strip(); amount=float(data.get('amount',0)); method=str(data.get('paymentMethod','Cash'))
                    if not category or not description or amount<=0 or method not in ('Cash','Bank transfer','POS'): return self.send(400,{'error':'Enter a valid expense, amount and payment method.'})
                    cur=c.execute('INSERT INTO expenses(category,description,amount,payment_method) VALUES(?,?,?,?)',(category,description,amount,method)); return self.send(201,dict(c.execute('SELECT * FROM expenses WHERE id=?',(cur.lastrowid,)).fetchone()))
                if self.path=='/api/customers/payment':
                    sid=int(data['saleId']); amount=round(float(data['amount']),2); method=str(data.get('paymentMethod','Cash')); sale=c.execute('SELECT * FROM sales WHERE id=?',(sid,)).fetchone()
                    if not sale or not sale['customer_id'] or amount<=0 or amount>sale['balance'] or method not in ('Cash','Bank transfer','POS'): return self.send(400,{'error':'Select a valid customer sale and enter a payment within its outstanding balance.'})
                    paid=round(sale['paid']+amount,2); balance=round(sale['total']-paid,2); c.execute('INSERT INTO customer_payments(customer_id,sale_id,amount,payment_method) VALUES(?,?,?,?)',(sale['customer_id'],sid,amount,method)); c.execute('UPDATE sales SET paid=?,balance=?,status=? WHERE id=?',(paid,balance,'paid' if balance<=0 else 'partial',sid)); return self.send(200,{'paid':paid,'balance':balance,'status':'paid' if balance<=0 else 'partial'})
                if self.path=='/api/products':
                    name=str(data.get('name','')).strip(); sku=str(data.get('sku','')).strip(); category=str(data.get('category','')).strip(); qty=float(data.get('openingQty',0)); price=float(data.get('price',0)); unit='yards' if category.lower()=='fabric' else 'pieces'
                    if not name or not category or not sku or qty<0 or price<0: return self.send(400,{'error':'Enter a valid product name, SKU, quantity and price.'})
                    image_url=str(data.get('imageUrl') or '').strip() or None
                    if image_url and (not image_url.startswith('https://') or len(image_url)>2048): return self.send(400,{'error':'Invalid product image URL.'})
                    cur=c.execute('INSERT INTO products(name,category,sku,qty,unit,price,reorder_level,image_url) VALUES(?,?,?,?,?,?,?,?)',(name,category,sku,qty,unit,price,float(data.get('reorderLevel',5)),image_url))
                    pid=cur.lastrowid
                    if qty>0: c.execute("INSERT INTO movements(product_id,type,quantity,note) VALUES(?,'opening',?,'Opening stock')",(pid,qty))
                    return self.send(201,row(c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()))
                if self.path=='/api/suppliers':
                    name=str(data.get('name','')).strip()
                    if not name: return self.send(400,{'error':'Supplier name is required.'})
                    cur=c.execute('INSERT INTO suppliers(name,phone,email,address,notes) VALUES(?,?,?,?,?)',(name,str(data.get('phone','')).strip(),str(data.get('email','')).strip(),str(data.get('address','')).strip(),str(data.get('notes','')).strip()))
                    return self.send(201,dict(c.execute('SELECT * FROM suppliers WHERE id=?',(cur.lastrowid,)).fetchone()))
                if self.path=='/api/purchases':
                    items=data.get('items',[]); supplier_id=data.get('supplierId'); supplier=c.execute('SELECT * FROM suppliers WHERE id=?',(supplier_id,)).fetchone() if supplier_id else None; supplier_name=supplier['name'] if supplier else str(data.get('supplierName','Walk-in supplier')).strip() or 'Walk-in supplier'; method=str(data.get('paymentMethod','Bank transfer')); notes=str(data.get('notes',''))
                    if method not in ('Cash','Bank transfer','POS') or not items: return self.send(400,{'error':'Add purchase items and choose a payment method.'})
                    c.execute('BEGIN IMMEDIATE'); prepared=[]; total=0.0
                    for item in items:
                        pid=int(item['productId']); qty=float(item['quantity']); cost=float(item['unitCost']); product=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
                        if not product or qty<=0 or cost<0: c.rollback(); return self.send(400,{'error':'Invalid purchase item.'})
                        line=round(qty*cost,2); total+=line; prepared.append((product,qty,cost,line))
                    reference='PUR-'+__import__('datetime').datetime.now().strftime('%Y%m%d-%H%M%S-%f'); cur=c.execute('INSERT INTO purchases(reference,supplier_id,supplier_name,payment_method,total,notes) VALUES(?,?,?,?,?,?)',(reference,supplier['id'] if supplier else None,supplier_name,method,round(total,2),notes)); purchase_id=cur.lastrowid
                    for product,qty,cost,line in prepared:
                        c.execute('INSERT INTO purchase_items(purchase_id,product_id,product_name,quantity,unit_cost,line_total) VALUES(?,?,?,?,?,?)',(purchase_id,product['id'],product['name'],qty,cost,line)); c.execute('UPDATE products SET qty=qty+? WHERE id=?',(qty,product['id'])); c.execute("INSERT INTO movements(product_id,type,quantity,unit_cost,note) VALUES(?,'purchase',?,?,?)",(product['id'],qty,cost,reference))
                    c.commit(); purchase=dict(c.execute('SELECT * FROM purchases WHERE id=?',(purchase_id,)).fetchone()); purchase['items']=[dict(x) for x in c.execute('SELECT product_id AS productId,product_name AS productName,quantity,unit_cost AS unitCost,line_total AS lineTotal FROM purchase_items WHERE purchase_id=?',(purchase_id,))]; return self.send(201,purchase)
                if self.path=='/api/adjustments':
                    pid=int(data['productId']); counted=float(data['countedQty']); reason=str(data.get('reason','Stock count correction')).strip(); product=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
                    if not product or counted<0: return self.send(400,{'error':'Enter a valid counted quantity.'})
                    delta=counted-product['qty']
                    if delta==0: return self.send(200,{'status':'unchanged','product':row(product)})
                    c.execute('BEGIN IMMEDIATE'); c.execute('UPDATE products SET qty=? WHERE id=?',(counted,pid)); cur=c.execute("INSERT INTO movements(product_id,type,quantity,note) VALUES(?,'adjustment',?,?)",(pid,abs(delta),f'{reason} ({"+" if delta>0 else "-"}{abs(delta):g})')); c.commit(); return self.send(200,{'status':'adjusted','difference':delta,'product':row(c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone())})
                if self.path=='/api/sales':
                    items=data.get('items',[]); method=str(data.get('paymentMethod','')); customer=str(data.get('customerName','Walk-in customer')).strip() or 'Walk-in customer'; customer_id=data.get('customerId'); paid=float(data.get('paidAmount',0) if data.get('credit',False) else 0)
                    if not data.get('credit',False): paid=None
                    if method not in ('Cash','Bank transfer','POS') or not items: return self.send(400,{'error':'Add at least one item and select a payment method.'})
                    if data.get('credit',False) and not customer_id: return self.send(400,{'error':'Credit sales must be linked to a registered customer.'})
                    c.execute('BEGIN IMMEDIATE'); requested={}; prepared=[]; total=0.0
                    for item in items:
                        pid=int(item['productId']); qty=float(item['quantity']); product=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
                        if not product or qty<=0: c.rollback(); return self.send(400,{'error':'Invalid product or quantity.'})
                        if pid in requested: requested[pid][1]+=qty
                        else: requested[pid]=[product,qty]
                    for product,qty in requested.values():
                        if product['qty']<qty: c.rollback(); return self.send(409,{'error':f"Insufficient stock for {product['name']}. Available: {product['qty']} {product['unit']}."})
                        line=round(qty*float(product['price']),2); total+=line; prepared.append((product,qty,line))
                    receipt='JMY-'+__import__('datetime').datetime.now().strftime('%Y%m%d-%H%M%S-%f')
                    if paid is not None and (paid<0 or paid>total): c.rollback(); return self.send(400,{'error':'Paid amount must be between zero and the sale total.'})
                    if paid is None: paid=round(total,2)
                    if customer_id and not c.execute('SELECT id FROM customers WHERE id=?',(customer_id,)).fetchone(): c.rollback(); return self.send(400,{'error':'Customer not found.'})
                    cur=c.execute('INSERT INTO sales(receipt_no,customer_name,payment_method,total,customer_id,paid,balance,status) VALUES(?,?,?,?,?,?,?,?)',(receipt,customer,method,round(total,2),customer_id,paid,round(total-paid,2),'paid' if paid>=total else 'partial' if paid>0 else 'unpaid')); sid=cur.lastrowid
                    if customer_id and paid>0: c.execute('INSERT INTO customer_payments(customer_id,sale_id,amount,payment_method) VALUES(?,?,?,?)',(customer_id,sid,paid,method))
                    for product,qty,line in prepared:
                        c.execute('INSERT INTO sale_items(sale_id,product_id,product_name,quantity,unit_price,line_total) VALUES(?,?,?,?,?,?)',(sid,product['id'],product['name'],qty,product['price'],line))
                        c.execute('UPDATE products SET qty=qty-? WHERE id=?',(qty,product['id']))
                        c.execute("INSERT INTO movements(product_id,type,quantity,note) VALUES(?,'sale',?,?)",(product['id'],qty,receipt))
                    c.commit(); sale=dict(c.execute('SELECT * FROM sales WHERE id=?',(sid,)).fetchone()); sale['items']=[dict(x) for x in c.execute('SELECT product_id AS productId,product_name AS productName,quantity,unit_price AS unitPrice,line_total AS lineTotal FROM sale_items WHERE sale_id=?',(sid,))]; return self.send(201,sale)
                if self.path=='/api/movements':
                    pid=int(data['productId']); kind=data['type']; qty=float(data['quantity']); cost=float(data.get('unitCost',0)); note=str(data.get('note',''))
                    if kind not in ('purchase','sale','adjustment') or qty<=0: return self.send(400,{'error':'Invalid stock movement.'})
                    c.execute('BEGIN IMMEDIATE'); p=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
                    if not p: c.rollback(); return self.send(404,{'error':'Product not found.'})
                    delta=-qty if kind=='sale' else qty
                    if p['qty']+delta<0: c.rollback(); return self.send(409,{'error':'Insufficient stock for this sale.'})
                    cur=c.execute('INSERT INTO movements(product_id,type,quantity,unit_cost,note) VALUES(?,?,?,?,?)',(pid,kind,qty,cost,note)); c.execute('UPDATE products SET qty=qty+? WHERE id=?',(delta,pid)); c.commit()
                    return self.send(201,row(c.execute('SELECT * FROM movements WHERE id=?',(cur.lastrowid,)).fetchone()))
                if self.path=='/api/backup/import':
                    if data.get('schemaVersion')==2 and isinstance(data.get('tables'),dict):
                        tables=('products','movements','suppliers','purchases','purchase_items','customers','sales','sale_items','expenses','customer_payments','audit_log')
                        if any(t not in data['tables'] or not isinstance(data['tables'][t],list) for t in tables): return self.send(400,{'error':'Backup is missing required table data.'})
                        c.execute('BEGIN IMMEDIATE'); c.execute('PRAGMA defer_foreign_keys=ON')
                        for table in ('customer_payments','sale_items','purchase_items','movements','sales','purchases','expenses','customers','suppliers','products','audit_log'): c.execute('DELETE FROM '+table)
                        for table in tables:
                            if table=='audit_log': c.execute('DELETE FROM audit_log')
                            for item in data['tables'].get(table,[]):
                                if not isinstance(item,dict): c.rollback(); return self.send(400,{'error':'Invalid backup row.'})
                                cols=list(item.keys()); allowed={x['name'] for x in c.execute('PRAGMA table_info('+table+')')}
                                if not cols or any(k not in allowed for k in cols): c.rollback(); return self.send(400,{'error':'Backup row contains unsupported fields.'})
                                sql='INSERT INTO '+table+'('+','.join(cols)+') VALUES('+','.join('?' for _ in cols)+')'; c.execute(sql,[item[k] for k in cols])
                        c.commit(); return self.send(200,{'status':'imported','schemaVersion':2})
                    if data.get('schemaVersion')!=1 or not isinstance(data.get('products'),list) or not isinstance(data.get('movements'),list): return self.send(400,{'error':'Invalid JMY backup file.'})
                    c.execute('BEGIN IMMEDIATE'); c.execute('DELETE FROM movements'); c.execute('DELETE FROM products')
                    for p in data['products']: c.execute('INSERT INTO products(id,name,category,sku,qty,unit,price,reorder_level,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(p['id'],p['name'],p['category'],p['sku'],p['qty'],p['unit'],p['price'],p.get('reorderLevel',5),p.get('createdAt','')))
                    for m in data['movements']: c.execute('INSERT INTO movements(id,product_id,type,quantity,unit_cost,note,created_at) VALUES(?,?,?,?,?,?,?)',(m['id'],m['productId'],m['type'],m['quantity'],m.get('unitCost',0),m.get('note',''),m.get('createdAt','')))
                    c.commit(); return self.send(200,{'status':'imported'})
            self.send(404,{'error':'Not found'})
        except sqlite3.IntegrityError as e: self.send(409,{'error':'That SKU already exists.'})
        except (ValueError,KeyError,TypeError) as e: self.send(400,{'error':f'Invalid request: {e}'})
        except Exception as e: self.send(500,{'error':str(e)})
if __name__=='__main__':
    port=int(os.environ.get('JMY_PORT','8787')); server=ThreadingHTTPServer(('127.0.0.1',port),Handler); print(f'JMY Textile running at http://127.0.0.1:{port} using {DB}',flush=True); server.serve_forever()
