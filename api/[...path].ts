import { bodyOf, options, requireWorkspace, send } from './_lib/cloud.js'
import { cloudIntelligence, cloudReports, cloudSnapshot } from './_lib/business.js'

export default async function handler(req: any, res: any) {
  if (req.method === 'OPTIONS') return options(req, res)
  const path = '/' + (Array.isArray(req.query.path) ? req.query.path.join('/') : String(req.query.path || ''))
  try {
    const { workspace } = await requireWorkspace(req)
    const workspaceId = workspace.workspaceId || workspace.workspace_id || workspace.id
    const snapshot = await cloudSnapshot(workspaceId)

    if (req.method === 'GET') {
      switch (path) {
        case '/health': return send(req, res, 200, { status: 'ok', database: 'Neon cloud', path: 'shared workspace' })
        case '/products': return send(req, res, 200, snapshot.products)
        case '/movements': return send(req, res, 200, snapshot.movements)
        case '/suppliers': return send(req, res, 200, snapshot.suppliers)
        case '/purchases': return send(req, res, 200, snapshot.purchases)
        case '/sales': return send(req, res, 200, snapshot.sales)
        case '/customers': return send(req, res, 200, snapshot.customers)
        case '/expenses': return send(req, res, 200, snapshot.expenses)
        case '/customer-payments': return send(req, res, 200, snapshot.customerPayments)
        case '/activity': return send(req, res, 200, snapshot.activity)
        case '/reports': return send(req, res, 200, cloudReports(snapshot))
        case '/intelligence': return send(req, res, 200, cloudIntelligence(snapshot))
        case '/assistant/status': return send(req, res, 200, { provider: 'rules', model: 'business-rules', installed: true, localOnly: false })
        case '/cctv/recordings': return send(req, res, 200, [])
        case '/backup/export':
          return send(req, res, 200, { schemaVersion: 2, cloudWorkspace: true, exportedAt: new Date().toISOString(),
            tables: { products: snapshot.products, suppliers: snapshot.suppliers, customers: snapshot.customers,
              sales: snapshot.sales, purchases: snapshot.purchases, expenses: snapshot.expenses,
              movements: snapshot.movements, customerPayments: snapshot.customerPayments, activity: snapshot.activity } })
        default:
          if (path.startsWith('/cctv/recordings/')) return send(req, res, 404, { error: 'CCTV recordings are stored on the device that captured them.' })
          return send(req, res, 404, { error: 'Cloud API route not found.' })
      }
    }

    if (req.method === 'POST' && path === '/assistant/chat') {
      const body = bodyOf(req)
      const question = String(body.question || '').toLowerCase()
      const report = cloudReports(snapshot)
      const intelligence = cloudIntelligence(snapshot)
      let answer = `I can summarize the shared JMY Textile workspace. It currently contains ${snapshot.products.length} products, ${snapshot.sales.length} sales and ${snapshot.customers.length} customers.`
      if (question.includes('low stock') || question.includes('reorder')) {
        answer = intelligence.lowStock.length
          ? `There are ${intelligence.lowStock.length} products at or below their reorder levels: ${intelligence.lowStock.slice(0, 8).map((p: any) => `${p.name} (${p.qty} ${p.unit})`).join(', ')}.`
          : 'No products are currently at or below their reorder levels.'
      } else if (question.includes('today') && question.includes('sale')) {
        answer = `Today: ${report.today.count} sales worth ${report.today.revenue.toLocaleString()} total; ${report.today.collected.toLocaleString()} collected and ${report.today.receivables.toLocaleString()} outstanding.`
      } else if (question.includes('receivable') || question.includes('outstanding') || question.includes('credit')) {
        const balance = snapshot.sales.reduce((sum: number, sale: any) => sum + sale.balance, 0)
        answer = `Total outstanding customer balances are ${balance.toLocaleString()}.`
      } else if (question.includes('top product') || question.includes('best selling')) {
        answer = intelligence.topProducts.length
          ? `Top selling products by recorded revenue: ${intelligence.topProducts.slice(0, 5).map((p: any) => `${p.productName} (${p.unitsSold} units)`).join(', ')}.`
          : 'There are no recorded sales yet.'
      }
      return send(req, res, 200, { answer, model: 'business-rules', provider: 'rules', localOnly: false })
    }

    if (req.method === 'POST' && path === '/backup/import') {
      return send(req, res, 403, { error: 'Cloud restore is disabled from the web preview. Restore on the desktop app, then sync the workspace.' })
    }
    if (req.method === 'POST' && path.startsWith('/cctv/recordings')) {
      return send(req, res, 403, { error: 'CCTV recordings stay on the capturing computer. Use the desktop app to record and manage footage.' })
    }
    if (['POST','PUT','PATCH','DELETE'].includes(String(req.method))) {
      return send(req, res, 403, { error: 'This online view is read-only. Make business changes on the desktop app and press Sync now to publish them here.' })
    }
    return send(req, res, 405, { error: 'Method not allowed.' })
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Cloud request failed.'
    const status = Number((error as any)?.status) || (/sign in|session|authentication/i.test(message) ? 401 : /workspace|member|access/i.test(message) ? 403 : 500)
    return send(req, res, status, { error: message })
  }
}

