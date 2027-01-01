import { createInternalNeonAuth } from '@neon/auth'
import { BetterAuthReactAdapter } from '@neon/auth/react/adapters'

const authUrl = import.meta.env.VITE_NEON_AUTH_URL || 'https://ep-gentle-feather-bjstld17.neonauth.c-3.eu-west-2.aws.neon.tech/jmy_textile/auth'
const neonAuth: any = authUrl
  ? createInternalNeonAuth(authUrl, { adapter: BetterAuthReactAdapter() })
  : null

export const authClient: any = neonAuth?.adapter || null
export const getAuthToken = async (): Promise<string | null> => neonAuth ? neonAuth.getJWTToken(false) : null
