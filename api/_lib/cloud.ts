import { neon } from '@neondatabase/serverless'
import { createRemoteJWKSet, jwtVerify } from 'jose'

let sqlClient: ReturnType<typeof neon> | null = null
let jwks: ReturnType<typeof createRemoteJWKSet> | null = null

export function sql(): any {
  if (!process.env.DATABASE_URL) throw new Error('Cloud database is not configured.')
  if (!sqlClient) sqlClient = neon(process.env.DATABASE_URL)
  return sqlClient
}

function keySet() {
  const url = process.env.NEON_AUTH_JWKS_URL
  if (!url) throw new Error('Authentication verification is not configured.')
  if (!jwks) jwks = createRemoteJWKSet(new URL(url))
  return jwks
}

export async function userFromRequest(req: any) {
  const header = String(req.headers?.authorization || '')
  const token = header.match(/^Bearer\s+(.+)$/i)?.[1]
  if (!token) throw Object.assign(new Error('Sign in to continue.'), { status: 401 })
  try {
    const authOrigin = new URL(process.env.NEON_AUTH_JWKS_URL!).origin
    const { payload } = await jwtVerify(token, keySet(), { algorithms: ['EdDSA'], issuer: authOrigin, audience: authOrigin })
    if (!payload.sub) throw new Error('Missing user identity.')
    return { id: String(payload.sub), email: typeof payload.email === 'string' ? payload.email : '' }
  } catch {
    throw Object.assign(new Error('Your session has expired. Sign in again.'), { status: 401 })
  }
}

export async function workspaceForUser(userId: string) {
  const rows = await sql()`
    SELECT w.id, w.name, m.role
    FROM jmy_workspaces w
    JOIN jmy_workspace_members m ON m.workspace_id = w.id
    WHERE w.slug = 'jmy-textile' AND m.user_id = ${userId}
    LIMIT 1
  `
  return rows[0] || null
}

export function send(req: any, res: any, status: number, body: unknown) {
  const origin = String(req.headers?.origin || '')
  const allowed = new Set([
    'http://localhost:5173', 'http://127.0.0.1:5173',
    'http://localhost:8787', 'http://127.0.0.1:8787',
    'http://localhost:4173', 'http://127.0.0.1:4173',
    'https://jmy-textile.vercel.app',
    'https://jmy-textile-echowavs.vercel.app',
    'https://jmy-textile.vercel.app',
  ])
  if (allowed.has(origin)) {
    res.setHeader('Access-Control-Allow-Origin', origin)
    res.setHeader('Vary', 'Origin')
  }
  res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type')
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('X-Content-Type-Options', 'nosniff')
  res.status(status).json(body)
}

export function options(req: any, res: any) {
  send(req, res, 204, {})
}

export function bodyOf(req: any): any {
  if (req.body && typeof req.body === 'object') return req.body
  if (typeof req.body === 'string') return JSON.parse(req.body)
  return {}
}

export async function requireWorkspace(req: any) {
  const user = await userFromRequest(req)
  const workspace = await workspaceForUser(user.id)
  if (!workspace) throw Object.assign(new Error('This account has not been added to the JMY Textile workspace.'), { status: 403 })
  return { user, workspace }
}
