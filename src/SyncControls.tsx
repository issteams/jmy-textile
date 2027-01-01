import { useCallback, useEffect, useRef, useState } from 'react'
import { authClient, getAuthToken } from './auth'
import { claimWorkspace, getCloudWorkspaceStatus, getLocalConflicts, getLocalSyncStatus, resolveLocalConflict, runSync, type LocalSyncStatus } from './sync'
import './SyncControls.css'

type Props = { onNotify: (message: string) => void }
const CLOUD_VIEW = typeof window !== 'undefined' && !['localhost','127.0.0.1'].includes(window.location.hostname)

export default function SyncControls({ onNotify }: Props) {
  const [user, setUser] = useState<any>(null)
  const [member, setMember] = useState(false)
  const [role, setRole] = useState<string | null>(null)
  const [inviteOpen, setInviteOpen] = useState(false)
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteMessage, setInviteMessage] = useState('')
  const [inviteBusy, setInviteBusy] = useState(false)
  const [needsClaim, setNeedsClaim] = useState(false)
  const [status, setStatus] = useState<LocalSyncStatus | null>(null)
  const [online, setOnline] = useState(navigator.onLine)
  const [busy, setBusy] = useState(false)
  const [authOpen, setAuthOpen] = useState(false)
  const [authMode, setAuthMode] = useState<'signin' | 'signup'>('signin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [setupCode, setSetupCode] = useState('')
  const [error, setError] = useState('')
  const [conflicts, setConflicts] = useState<any[]>([])
  const [conflictOpen, setConflictOpen] = useState(false)
  const syncLock = useRef(false)

  const refreshLocal = useCallback(async () => {
    try { setStatus(await getLocalSyncStatus()) } catch { /* local service may still be starting */ }
  }, [])

  const refreshMembership = useCallback(async () => {
    if (!user || !authClient) return
    try {
      const remote = await getCloudWorkspaceStatus()
      setMember(Boolean(remote.isMember))
      setRole(remote.role || null)
      setNeedsClaim(Boolean(remote.needsClaim))
      if (remote.isMember) { setNeedsClaim(false); if (CLOUD_VIEW) setAuthOpen(false) }
      if (CLOUD_VIEW && !remote.isMember) { setAuthOpen(true); setError(remote.needsClaim ? 'Enter the one-time workspace setup code to claim this shop.' : 'This account does not have workspace access yet.') }
    } catch { setMember(false) }
  }, [user])

  const refreshConflicts = useCallback(async () => {
    const rows = await getLocalConflicts()
    setConflicts(rows)
    setConflictOpen(rows.length > 0)
  }, [])

  useEffect(() => {
    const onOnline = () => setOnline(true)
    const onOffline = () => setOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    if (!CLOUD_VIEW) refreshLocal()
    if (authClient) {
      authClient.getSession().then((result: any) => { const current = result?.data?.user || null; setUser(current); if (CLOUD_VIEW && !current) setAuthOpen(true) }).catch(() => { setUser(null); if (CLOUD_VIEW) setAuthOpen(true) })
    }
    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [refreshLocal])

  useEffect(() => { refreshMembership() }, [refreshMembership])

  useEffect(() => {
    if (CLOUD_VIEW || !user || !member || !online) return
    const timer = window.setInterval(async () => {
      if (syncLock.current) return
      syncLock.current = true
      try {
        const result = await runSync()
        setStatus(result.status)
        if (result.conflicts) await refreshConflicts()
      } catch { /* retry on the next interval or manual sync */ }
      finally { syncLock.current = false }
    }, 60000)
    return () => window.clearInterval(timer)
  }, [user, member, online, refreshConflicts])

  const syncNow = async () => {
    if (CLOUD_VIEW) { window.location.reload(); return }
    if (!user) { setAuthOpen(true); return }
    if (!online) { onNotify('Offline. Your changes are safe on this computer and will sync when connection returns.'); return }
    if (!member) { setAuthOpen(true); setError(needsClaim ? 'Enter the workspace setup code to connect this first device.' : 'This account does not have workspace access yet.'); return }
    if (syncLock.current) return
    syncLock.current = true
    setBusy(true)
    try {
      const result = await runSync()
      setStatus(result.status)
      if (result.conflicts) {
        await refreshConflicts()
        onNotify(`${result.conflicts} synchronization conflict${result.conflicts === 1 ? '' : 's'} need review.`)
      } else onNotify(`Sync complete · ${result.pushed} sent · ${result.pulled} received`)
    } catch (e) { onNotify(e instanceof Error ? e.message : 'Synchronization failed.') }
    finally { setBusy(false) }
  }

  const authenticate = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!authClient) return
    setBusy(true); setError('')
    try {
      if (authMode === 'signup') {
        const result = await authClient.signUp.email({ name: name.trim(), email: email.trim(), password })
        if (result?.error) throw new Error(result.error.message || 'Account creation failed.')
      } else {
        const result = await authClient.signIn.email({ email: email.trim(), password })
        if (result?.error) throw new Error(result.error.message || 'Sign in failed.')
      }
      const session = await authClient.getSession()
      setUser(session?.data?.user || null)
      const remote = await getCloudWorkspaceStatus()
      setMember(Boolean(remote.isMember)); setRole(remote.role || null); setNeedsClaim(Boolean(remote.needsClaim))
      if (remote.isMember) {
        setAuthOpen(false); setPassword(''); setSetupCode('')
        if (CLOUD_VIEW) { window.location.reload(); return }
        onNotify('Signed in to JMY Textile cloud workspace.')
      } else if (remote.needsClaim) {
        setNeedsClaim(true)
        if (setupCode.trim()) {
          await claimWorkspace(setupCode.trim())
          setMember(true); setRole('owner'); setNeedsClaim(false); setAuthOpen(false); setPassword(''); setSetupCode('')
          if (CLOUD_VIEW) { window.location.reload(); return }
          onNotify('JMY Textile workspace connected.')
        } else setError('Account ready. Enter the one-time workspace setup code below to claim the shop.')
      } else setError('This account is not a member of the JMY Textile workspace. Ask the owner for access.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Authentication failed.') }
    finally { setBusy(false) }
  }

  const claim = async () => {
    setBusy(true); setError('')
    try {
      await claimWorkspace(setupCode.trim())
      setMember(true); setRole('owner'); setNeedsClaim(false); setAuthOpen(false); setPassword(''); setSetupCode('')
      if (CLOUD_VIEW) { window.location.reload(); return }
      onNotify('JMY Textile workspace connected.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Workspace claim failed.') }
    finally { setBusy(false) }
  }

  const signOut = async () => {
    try { await authClient?.signOut() } catch { /* local state is cleared even if the provider is offline */ }
    setUser(null); setMember(false); setRole(null); setNeedsClaim(false)
    if (CLOUD_VIEW) { window.location.reload(); return }
    onNotify('Signed out of cloud sync. Local shop mode remains available.')
  }

  const inviteViewer = async (event: React.FormEvent) => {
    event.preventDefault(); setInviteBusy(true); setInviteMessage('')
    try {
      const token = await getAuthToken()
      const response = await fetch('/api/sync/invite', { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) }, body: JSON.stringify({ email: inviteEmail.trim() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Viewer invitation failed.')
      setInviteMessage('Viewer access granted to ' + data.email + '. They can now sign in to view the workspace.')
      setInviteEmail('')
    } catch (e) { setInviteMessage(e instanceof Error ? e.message : 'Viewer invitation failed.') }
    finally { setInviteBusy(false) }
  }

  const chooseConflict = async (item: any, choice: 'local' | 'cloud') => {
    setBusy(true)
    try {
      await resolveLocalConflict(item.tableName, item.recordUuid, choice)
      const remaining = await getLocalConflicts()
      setConflicts(remaining)
      if (!remaining.length) {
        setConflictOpen(false)
        const result = await runSync()
        setStatus(result.status)
      }
      await refreshLocal()
    } catch (e) { onNotify(e instanceof Error ? e.message : 'Could not resolve conflict.') }
    finally { setBusy(false) }
  }

  if (!authClient) return <span className="sync-unconfigured">Local mode</span>

  return <>
    <div className="sync-controls">
      {user ? <>
        <span className={`sync-indicator ${online ? 'online' : 'offline'}`} title={online ? 'Internet connection available' : 'Offline'}>{online ? 'Online' : 'Offline'}</span>
        <button className="sync-button" onClick={member ? syncNow : () => { setAuthOpen(true); setError(needsClaim ? 'Enter the workspace setup code to connect this first device.' : 'This account needs workspace access.') }} disabled={busy || (member && !online)}>
          {busy ? 'Working…' : !member ? 'Connect workspace' : CLOUD_VIEW ? 'Refresh data' : status?.conflicts ? `Resolve ${status.conflicts}` : status?.pending ? `Sync ${status.pending}` : 'Sync now'}
        </button>
        {CLOUD_VIEW && role === 'owner' && <button className="sync-account" onClick={() => { setInviteOpen(true); setInviteMessage('') }}>Invite viewer</button>}
        <button className="sync-account" title={user.email || 'Signed in'} onClick={signOut}>Sign out</button>
      </> : <button className="sync-button" onClick={() => { setAuthOpen(true); setError('') }}>{CLOUD_VIEW ? 'Sign in to view' : 'Sign in to sync'}</button>}
    </div>

    {authOpen && <div className="sync-overlay" onClick={e => { if (e.target === e.currentTarget) setAuthOpen(false) }}>
      <form className="sync-modal" onSubmit={authenticate}>
        <div className="sync-modal-head"><div><b>JMY Textile Cloud</b><small>{CLOUD_VIEW ? 'Shared cloud workspace · read-only web view' : 'One workspace across your shop computers'}</small></div><button type="button" onClick={() => setAuthOpen(false)}>×</button></div>
        {!user && <div className="sync-tabs"><button type="button" className={authMode === 'signin' ? 'active' : ''} onClick={() => { setAuthMode('signin'); setError('') }}>Sign in</button><button type="button" className={authMode === 'signup' ? 'active' : ''} onClick={() => { setAuthMode('signup'); setError('') }}>Create account</button></div>}
        {!user ? <>
          {authMode === 'signup' && <label>Your name<input value={name} onChange={e => setName(e.target.value)} required autoComplete="name" placeholder="Shop administrator"/></label>}
          <label>Email address<input type="email" value={email} onChange={e => setEmail(e.target.value)} required autoComplete="email" placeholder="you@example.com"/></label>
          <label>Password<input type="password" value={password} onChange={e => setPassword(e.target.value)} required minLength={8} autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'} placeholder="At least 8 characters"/></label>
        </> : <div className="sync-signed-in">Signed in as <b>{user.email}</b></div>}
        {needsClaim && <label>One-time workspace setup code<input value={setupCode} onChange={e => setSetupCode(e.target.value)} required placeholder="Enter setup code" autoComplete="off"/></label>}
        {error && <p className="sync-error">{error}</p>}
        <div className="sync-modal-actions">
          <button type="button" className="secondary" onClick={() => setAuthOpen(false)}>Cancel</button>
          {user && needsClaim ? <button type="button" className="primary" disabled={busy || !setupCode.trim()} onClick={claim}>{busy ? 'Connecting…' : 'Connect workspace'}</button> : <button className="primary" disabled={busy}>{busy ? 'Please wait…' : authMode === 'signup' ? 'Create account' : 'Sign in'}</button>}
        </div>
        <p className="sync-footnote">Your shop continues working locally when the internet is unavailable.</p>
      </form>
    </div>}

    {inviteOpen && <div className="sync-overlay" onClick={e => { if (e.target === e.currentTarget) setInviteOpen(false) }}>
      <form className="sync-modal" onSubmit={inviteViewer}>
        <div className="sync-modal-head"><div><b>Invite a viewer</b><small>Give another JMY Textile account read-only access.</small></div><button type="button" onClick={() => setInviteOpen(false)}>×</button></div>
        <label>Viewer email address<input type="email" value={inviteEmail} onChange={e => setInviteEmail(e.target.value)} required placeholder="viewer@example.com"/></label>
        <p className="sync-footnote">They must create a JMY Textile account first. Their role will be read-only.</p>
        {inviteMessage && <p className={inviteMessage.startsWith('Viewer access granted') ? 'sync-success' : 'sync-error'}>{inviteMessage}</p>}
        <div className="sync-modal-actions"><button type="button" className="secondary" onClick={() => setInviteOpen(false)}>Close</button><button className="primary" disabled={inviteBusy || !inviteEmail.trim()}>{inviteBusy ? 'Inviting…' : 'Grant view access'}</button></div>
      </form>
    </div>}

    {conflictOpen && <div className="sync-overlay" onClick={e => { if (e.target === e.currentTarget) setConflictOpen(false) }}>
      <div className="sync-modal sync-conflict-modal">
        <div className="sync-modal-head"><div><b>Sync conflicts</b><small>Choose which version to keep for each changed record.</small></div><button type="button" onClick={() => setConflictOpen(false)}>×</button></div>
        {conflicts.map(item => <div className="sync-conflict" key={`${item.tableName}-${item.recordUuid}`}>
          <b>{item.tableName.replaceAll('_', ' ')} · {item.localPayload?.name || item.localPayload?.sku || item.localPayload?.receipt_no || item.recordUuid.slice(0, 8)}</b>
          <small>Local and cloud versions changed separately.</small>
          <div><button className="secondary" disabled={busy} onClick={() => chooseConflict(item, 'cloud')}>Use cloud version</button><button className="primary" disabled={busy} onClick={() => chooseConflict(item, 'local')}>Keep this computer</button></div>
        </div>)}
        {!conflicts.length && <p className="sync-footnote">No unresolved conflicts.</p>}
      </div>
    </div>}
  </>
}
