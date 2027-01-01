import { getAuthToken } from './auth'
export type Product={id:number;name:string;category:string;sku:string;qty:number;unit:string;price:number;reorderLevel:number;createdAt:string}
export type StockMovement={id:number;productId:number;type:'opening'|'purchase'|'sale'|'adjustment';quantity:number;unitCost:number;note:string;createdAt:string}
const API='/api'
const CLOUD_HOST=typeof window!=='undefined'&&!['localhost','127.0.0.1'].includes(window.location.hostname)
async function authHeaders():Promise<Record<string,string>>{if(!CLOUD_HOST)return {};const token=await getAuthToken().catch(()=>null);return token?{Authorization:`Bearer ${token}`}:{}}
async function call<T>(path:string,init?:RequestInit):Promise<T>{const headers={...(await authHeaders()),'Content-Type':'application/json',...(init?.headers||{})};const r=await fetch(API+path,{...init,headers});const data=await r.json();if(!r.ok)throw new Error(data.error||'Database request failed');return data as T}
export const listProducts=()=>call<Product[]>('/products')
export const listMovements=()=>call<StockMovement[]>('/movements')
export const addProduct=(p:{name:string;category:string;sku:string;openingQty:number;price:number;reorderLevel:number})=>call<Product>('/products',{method:'POST',body:JSON.stringify(p)})
export const addMovement=(m:{productId:number;type:'purchase'|'sale'|'adjustment';quantity:number;unitCost?:number;note?:string})=>call<StockMovement>('/movements',{method:'POST',body:JSON.stringify(m)})
export async function exportBackup(){const r=await fetch(API+'/backup/export',{headers:await authHeaders()});const data=await r.json();if(!r.ok)throw new Error(data.error||'Backup export failed');return new Blob([JSON.stringify(data,null,2)],{type:'application/json'})}
export async function importBackup(file:File){return call('/backup/import',{method:'POST',body:await file.text()})}
export type Sale={id:number;receipt_no:string;customer_name:string;customer_id:number|null;payment_method:string;total:number;paid:number;balance:number;status:string;created_at:string;items:{productId:number;productName:string;quantity:number;unitPrice:number;lineTotal:number}[]}
export const listSales=()=>call<Sale[]>('/sales')
export const completeSale=(sale:{customerName:string;customerId?:number;credit?:boolean;paidAmount?:number;paymentMethod:'Cash'|'Bank transfer'|'POS';items:{productId:number;quantity:number}[]})=>call<Sale>('/sales',{method:'POST',body:JSON.stringify(sale)})
export type Supplier={id:number;name:string;phone:string;email:string;address:string;notes:string;created_at:string}
export type Purchase={id:number;reference:string;supplier_name:string;payment_method:string;total:number;notes:string;created_at:string;items:{productId:number;productName:string;quantity:number;unitCost:number;lineTotal:number}[]}
export const listSuppliers=()=>call<Supplier[]>('/suppliers')
export const createSupplier=(s:{name:string;phone?:string;email?:string;address?:string;notes?:string})=>call<Supplier>('/suppliers',{method:'POST',body:JSON.stringify(s)})
export const listPurchases=()=>call<Purchase[]>('/purchases')
export const createPurchase=(p:{supplierId?:number;supplierName?:string;paymentMethod:'Cash'|'Bank transfer'|'POS';notes?:string;items:{productId:number;quantity:number;unitCost:number}[]})=>call<Purchase>('/purchases',{method:'POST',body:JSON.stringify(p)})
export const adjustStock=(a:{productId:number;countedQty:number;reason:string})=>call<{status:string;difference?:number;product:Product}>('/adjustments',{method:'POST',body:JSON.stringify(a)})

export type Customer={id:number;name:string;phone:string;email:string;address:string;notes:string;created_at:string;sales_count:number;total_spent:number;balance:number}
export type Expense={id:number;category:string;description:string;amount:number;payment_method:string;created_at:string}
export type CustomerPayment={id:number;customer_id:number;sale_id:number;amount:number;payment_method:string;created_at:string;customer_name?:string;receipt_no?:string}
export type BusinessReport={today:{count:number;revenue:number;collected:number;receivables:number};todayPurchases:number;todayExpenses:number;monthRevenue:number;monthCollected:number;monthExpenses:number;recentExpenses:Expense[];monthly:{month:string;revenue:number}[]}
export const listCustomers=()=>call<Customer[]>('/customers')
export const createCustomer=(c:{name:string;phone?:string;email?:string;address?:string;notes?:string})=>call<Customer>('/customers',{method:'POST',body:JSON.stringify(c)})
export const recordCustomerPayment=(p:{saleId:number;amount:number;paymentMethod:'Cash'|'Bank transfer'|'POS'})=>call<{paid:number;balance:number;status:string}>('/customers/payment',{method:'POST',body:JSON.stringify(p)})
export const listExpenses=()=>call<Expense[]>('/expenses')
export const createExpense=(e:{category:string;description:string;amount:number;paymentMethod:'Cash'|'Bank transfer'|'POS'})=>call<Expense>('/expenses',{method:'POST',body:JSON.stringify(e)})
export const getBusinessReport=()=>call<BusinessReport>('/reports')

export const listCustomerPayments=()=>call<CustomerPayment[]>('/customer-payments')

export type ActivityEntry={id:number;action:string;entity_type:string;entity_id:number|null;description:string;created_at:string}
export const listActivity=()=>call<ActivityEntry[]>('/activity')
export const getSystemHealth=()=>call<{status:string;database:string;path:string}>('/health')

export type IntelligenceReport={lowStock:{id:number;name:string;sku:string;qty:number;unit:string;reorderLevel:number}[];topProducts:{productId:number;productName:string;unitsSold:number;revenue:number}[];slowMoving:{id:number;name:string;sku:string;qty:number;unit:string;reorderLevel:number;soldLast30:number;lastSold:string|null}[];topCustomers:{id:number;name:string;phone:string;orders:number;revenue:number;balance:number}[];dailySales:{day:string;orders:number;revenue:number}[];productCount:number;stockUnits:number}
export const getIntelligence=()=>call<IntelligenceReport>('/intelligence')

export type LocalAssistantStatus={provider:string;model:string;installed:boolean;localOnly:boolean}
export const getAssistantStatus=()=>call<LocalAssistantStatus>('/assistant/status')
export const askLocalAssistant=(question:string)=>call<{answer:string;model:string;provider:string;localOnly:boolean}>('/assistant/chat',{method:'POST',body:JSON.stringify({question})})
