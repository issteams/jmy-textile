import { sql } from './cloud.js'
const TABLES=['products','suppliers','customers','sales','purchases','expenses','movements','sale_items','purchase_items','customer_payments','audit_log']
const n=(v:any)=>Number(v||0)
const uuid=(v:any)=>String(v||'').replace(/-/g,'').toLowerCase()
const maps=(rows:any)=>Object.fromEntries(TABLES.map(t=>[t,new Map<string,any>((rows[t]||[]).map((r:any)=>[r.uuid,r]))]))
export async function cloudSnapshot(workspaceId:string){
 const data=await sql()`SELECT table_name,record_id,record_uuid,payload FROM jmy_sync_records WHERE workspace_id=${workspaceId}::uuid AND NOT deleted`
 const rows:any=Object.fromEntries(TABLES.map(t=>[t,[]]))
 for(const r of data){if(rows[r.table_name])rows[r.table_name].push({id:n(r.record_id),uuid:uuid(r.record_uuid),p:typeof r.payload==='string'?JSON.parse(r.payload):(r.payload||{})})}
 const m=maps(rows),id=(t:string,u:any)=>u?(m[t]?.get(uuid(u))?.id??null):null
 const products=rows.products.map((r:any)=>({id:r.id,name:r.p.name,category:r.p.category,sku:r.p.sku,qty:n(r.p.qty),unit:r.p.unit||'pieces',price:n(r.p.price),reorderLevel:n(r.p.reorder_level??r.p.reorderLevel),createdAt:r.p.created_at||'',imageUrl:r.p.image_url||r.p.imageUrl||null}))
 const suppliers=rows.suppliers.map((r:any)=>({id:r.id,name:r.p.name,phone:r.p.phone||'',email:r.p.email||'',address:r.p.address||'',notes:r.p.notes||'',created_at:r.p.created_at||''}))
 const saleItems=rows.sale_items.map((r:any)=>({saleUuid:uuid(r.p.sale_sync_uuid),productId:id('products',r.p.product_sync_uuid),productName:r.p.product_name,quantity:n(r.p.quantity),unitPrice:n(r.p.unit_price),lineTotal:n(r.p.line_total)}))
 const purchaseItems=rows.purchase_items.map((r:any)=>({purchaseUuid:uuid(r.p.purchase_sync_uuid),productId:id('products',r.p.product_sync_uuid),productName:r.p.product_name,quantity:n(r.p.quantity),unitCost:n(r.p.unit_cost),lineTotal:n(r.p.line_total)}))
 const sales=rows.sales.map((r:any)=>({id:r.id,uuid:r.uuid,receipt_no:r.p.receipt_no,customer_name:r.p.customer_name||'Walk-in customer',customer_id:id('customers',r.p.customer_sync_uuid),customer_sync_uuid:r.p.customer_sync_uuid||null,payment_method:r.p.payment_method,total:n(r.p.total),paid:n(r.p.paid),balance:n(r.p.balance),status:r.p.status,created_at:r.p.created_at||'',items:saleItems.filter((x:any)=>x.saleUuid===r.uuid).map((x:any)=>x)}))
 const purchases=rows.purchases.map((r:any)=>({id:r.id,uuid:r.uuid,reference:r.p.reference,supplier_id:id('suppliers',r.p.supplier_sync_uuid),supplier_name:r.p.supplier_name||'Walk-in supplier',payment_method:r.p.payment_method,total:n(r.p.total),notes:r.p.notes||'',created_at:r.p.created_at||'',items:purchaseItems.filter((x:any)=>x.purchaseUuid===r.uuid).map((x:any)=>x)}))
 const customers=rows.customers.map((r:any)=>{const s=sales.filter((x:any)=>uuid(x.customer_sync_uuid)===r.uuid);return{id:r.id,name:r.p.name,phone:r.p.phone||'',email:r.p.email||'',address:r.p.address||'',notes:r.p.notes||'',created_at:r.p.created_at||'',sales_count:s.length,total_spent:s.reduce((a:number,x:any)=>a+x.total,0),balance:s.reduce((a:number,x:any)=>a+x.balance,0)}})
 const expenses=rows.expenses.map((r:any)=>({id:r.id,category:r.p.category,description:r.p.description,amount:n(r.p.amount),payment_method:r.p.payment_method,created_at:r.p.created_at||''}))
 const movements=rows.movements.map((r:any)=>({id:r.id,productId:id('products',r.p.product_sync_uuid),type:r.p.type,quantity:n(r.p.quantity),unitCost:n(r.p.unit_cost),note:r.p.note||'',createdAt:r.p.created_at||''}))
 const customerPayments=rows.customer_payments.map((r:any)=>({id:r.id,customer_id:id('customers',r.p.customer_sync_uuid),sale_id:id('sales',r.p.sale_sync_uuid),amount:n(r.p.amount),payment_method:r.p.payment_method,created_at:r.p.created_at||'',customer_name:customers.find((x:any)=>x.id===id('customers',r.p.customer_sync_uuid))?.name||'',receipt_no:sales.find((x:any)=>x.uuid===uuid(r.p.sale_sync_uuid))?.receipt_no||''}))
 const activity=rows.audit_log.map((r:any)=>({id:r.id,action:r.p.action,entity_type:r.p.entity_type,entity_id:r.p.entity_id??null,description:r.p.description||'',created_at:r.p.created_at||''}))
 return {products,suppliers,customers,sales,purchases,expenses,movements,customerPayments,activity}
}
const dateKey=(v:any)=>new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Lagos',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(String(v).replace(' ','T')+'Z'))
export function cloudReports(s:any){
 const today=dateKey(new Date()),month=today.slice(0,7),ts=s.sales.filter((x:any)=>dateKey(x.created_at)===today),tp=s.customerPayments.filter((x:any)=>dateKey(x.created_at)===today),ms=s.sales.filter((x:any)=>dateKey(x.created_at).slice(0,7)===month),mp=s.customerPayments.filter((x:any)=>dateKey(x.created_at).slice(0,7)===month)
 const collected=(sales:any[],payments:any[])=>sales.reduce((a:number,x:any)=>a+x.paid,0)+payments.reduce((a:number,x:any)=>a+x.amount,0)
 const monthlyMap=new Map<string,number>();for(const x of s.sales){const k=dateKey(x.created_at).slice(0,7);monthlyMap.set(k,(monthlyMap.get(k)||0)+x.total)}
 return {today:{count:ts.length,revenue:ts.reduce((a:number,x:any)=>a+x.total,0),collected:collected(ts,tp),receivables:ts.reduce((a:number,x:any)=>a+x.balance,0)},
 todayPurchases:s.purchases.filter((x:any)=>dateKey(x.created_at)===today).reduce((a:number,x:any)=>a+x.total,0),
 todayExpenses:s.expenses.filter((x:any)=>dateKey(x.created_at)===today).reduce((a:number,x:any)=>a+x.amount,0),
 monthRevenue:ms.reduce((a:number,x:any)=>a+x.total,0),monthCollected:collected(ms,mp),
 monthExpenses:s.expenses.filter((x:any)=>dateKey(x.created_at).slice(0,7)===month).reduce((a:number,x:any)=>a+x.amount,0),
 recentExpenses:[...s.expenses].sort((a:any,b:any)=>b.created_at.localeCompare(a.created_at)).slice(0,10),
 monthly:[...monthlyMap.entries()].sort((a,b)=>b[0].localeCompare(a[0])).slice(0,6).map(([month,revenue])=>({month,revenue}))}
}
export function cloudIntelligence(s:any){
 const lowStock=s.products.filter((p:any)=>p.qty<=p.reorderLevel).map((p:any)=>({id:p.id,name:p.name,sku:p.sku,qty:p.qty,unit:p.unit,reorderLevel:p.reorderLevel}))
 const top=new Map<string,any>();for(const sale of s.sales)for(const item of sale.items){const k=String(item.productId),v=top.get(k)||{productId:item.productId,productName:item.productName,unitsSold:0,revenue:0};v.unitsSold+=item.quantity;v.revenue+=item.lineTotal;top.set(k,v)}
 const topProducts=[...top.values()].sort((a,b)=>b.revenue-a.revenue).slice(0,10)
 const cutoff=Date.now()-30*86400000
 const slowMoving=s.products.map((p:any)=>{const items=s.sales.filter((x:any)=>new Date(String(x.created_at).replace(' ','T')+'Z').getTime()>=cutoff).flatMap((x:any)=>x.items.filter((i:any)=>i.productId===p.id).map((i:any)=>({quantity:i.quantity,date:x.created_at})));return{id:p.id,name:p.name,sku:p.sku,qty:p.qty,unit:p.unit,reorderLevel:p.reorderLevel,soldLast30:items.reduce((a:number,x:any)=>a+x.quantity,0),lastSold:items.map((x:any)=>x.date).sort().at(-1)||null}}).sort((a:any,b:any)=>a.soldLast30-b.soldLast30||b.qty-a.qty).slice(0,12)
 const topCustomers=s.customers.map((c:any)=>{const x=s.sales.filter((v:any)=>v.customer_id===c.id);return{id:c.id,name:c.name,phone:c.phone,orders:x.length,revenue:x.reduce((a:number,v:any)=>a+v.total,0),balance:x.reduce((a:number,v:any)=>a+v.balance,0)}}).sort((a:any,b:any)=>b.revenue-a.revenue).slice(0,10)
 const days=new Map<string,any>(),start=Date.now()-13*86400000;for(const x of s.sales){const day=dateKey(x.created_at);if(new Date(day+'T00:00:00+01:00').getTime()<start)continue;const v=days.get(day)||{day,orders:0,revenue:0};v.orders++;v.revenue+=x.total;days.set(day,v)}
 return {lowStock,topProducts,slowMoving,topCustomers,dailySales:[...days.values()].sort((a,b)=>a.day.localeCompare(b.day)),productCount:s.products.length,stockUnits:s.products.reduce((a:number,p:any)=>a+p.qty,0)}
}

