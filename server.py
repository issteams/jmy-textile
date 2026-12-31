e).write_bytes(raw)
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
                    cur=c.execute('INSERT INTO products(name,category,sku,qty,unit,price,reorder_level) VALUES(?,?,?,?,?,?,?)',(name,category,sku,qty,unit,price,float(data.get('reorderLevel',5))))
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
                    c.execute('BEGIN IMMEDIATE'); prepared=[]; total=0.0
                    for item in items:
                        pid=int(item['productId']); qty=float(item['quantity']); product=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
                        if not product or qty<=0: c.rollback(); return self.send(400,{'error':'Invalid product or quantity.'})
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
    port=int(os.environ.get('JMY_PORT','8787')); server=ThreadingHTTPServer(('127.0.0.1',port),Handler); print(f'JMY Textile API running at http://127.0.0.1:{port} using {DB}',flush=True); server.serve_forever()
