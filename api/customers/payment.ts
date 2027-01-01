import { handleBusinessApi } from '../_lib/business-handler.js'

export default function handler(req: any, res: any) {
  return handleBusinessApi(req, res, '/customers/payment')
}
