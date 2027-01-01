import { authClient, getAuthToken } from './auth'

const cloudApiBase = String(import.meta.env.VITE_CLOUD_API_URL || 'https://jmy-textile-echowavs.vercel.app/api')
const CLOUD_API = cloudApiBase.endsWith('/') ? cloudApiBase.slice(0, -1) : cloudApiBase

export type LocalSyncStatus = {
  deviceId: string
  pending: number
  conflicts: number
  cursor: number
  lastSyncAt: string | null
}

async function local<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/sync/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) throw new Error(data.error || 'Local synchronization request failed.')
  return data as T
}

async function accessToken(): Promise<string> {
  if (!authClient) throw new Error('Online synchronization is not configured in this installation.')
  const token = await getAuthToken()
  if (!token) throw new Error('Sign in to synchronize this workspace.')
  return token
}

async function cloud<T>(path: string, token: string, body?: unknown): Promise<T> {
  if (!CLOUD_API) throw new Error('The cloud synchronization endpoint is not configured.')
  const response = await fetch(`${CLOUD_API}/sync/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { Authorization: `Bearer ${token}`, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) throw new Error(data.error || 'Cloud synchronization request failed.')
  return data as T
}

export async function getLocalSyncStatus() {
  return local<LocalSyncStatus>('status')
}

export async function getLocalConflicts() {
  return local<any[]>('conflicts')
}

export async function getCloudWorkspaceStatus() {
  const token = await accessToken()
  return cloud<any>('status', token)
}

export async function claimWorkspace(setupCode: string) {
  const token = await accessToken()
  return cloud<any>('claim', token, { setupCode })
}

export async function resolveLocalConflict(tableName: string, recordUuid: string, choice: 'local' | 'cloud') {
  return local<any>('resolve', { tableName, recordUuid, choice })
}

export async function runSync() {
  const token = await accessToken()
  const workspace = await cloud<any>('status', token)
  if (!workspace.isMember) {
    if (workspace.needsClaim) throw new Error('Claim the JMY Textile workspace with its setup code before synchronizing.')
    throw new Error('This account is not a member of the JMY Textile workspace. Ask the owner for access.')
  }

  let pushed = 0
  let cursor = (await getLocalSyncStatus()).cursor
  for (let page = 0; page < 20; page++) {
    const batch = await local<any>('changes?limit=200')
    if (!batch.changes?.length) break
    const result = await cloud<any>('push', token, {
      deviceId: batch.deviceId,
      deviceName: navigator.platform || 'JMY device',
      changes: batch.changes,
    })
    if (result.accepted?.length) {
      await local('ack', { accepted: result.accepted })
      pushed += result.accepted.length
    }
    if (result.conflicts?.length) {
      await local('conflicts', { conflicts: result.conflicts })
      const status = await getLocalSyncStatus()
      return { status, pushed, pulled: 0, conflicts: result.conflicts.length }
    }
    if (!batch.remaining) break
  }

  let pulled = 0
  for (let page = 0; page < 20; page++) {
    const result = await cloud<any>(`pull?cursor=${cursor}&limit=250`, token)
    if (result.events?.length) {
      const applied = await local<any>('apply', { events: result.events, nextCursor: result.nextCursor })
      pulled += Number(applied.applied || 0)
    } else if (result.nextCursor > cursor) {
      await local('apply', { events: [], nextCursor: result.nextCursor })
    }
    cursor = Number(result.nextCursor || cursor)
    if (!result.hasMore || !result.events?.length) break
  }
  return { status: await getLocalSyncStatus(), pushed, pulled, conflicts: 0 }
}
