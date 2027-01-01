import { createHash, createHmac, randomUUID } from 'node:crypto'
import { requireWorkspace, send, options, bodyOf } from './cloud.js'

const MIME_EXT: Record<string,string> = {'image/jpeg':'jpg','image/png':'png','image/webp':'webp','image/avif':'avif'}
const encode = (value:string) => encodeURIComponent(value).replace(/[!'()*]/g, c => '%'+c.charCodeAt(0).toString(16).toUpperCase())
const hmac = (key:Buffer|string, value:string) => createHmac('sha256',key).update(value,'utf8').digest()
const hex = (value:Buffer) => value.toString('hex')

export default async function mediaPresign(req:any,res:any) {
  if(req.method==='OPTIONS') return options(req,res)
  if(req.method!=='POST') return send(req,res,405,{error:'Method not allowed.'})
  try {
    const {workspace}=await requireWorkspace(req)
    if(workspace.role==='viewer') return send(req,res,403,{error:'Viewer accounts cannot upload product images.'})
    const body=bodyOf(req)
    const contentType=String(body.contentType||'')
    const size=Number(body.size||0)
    const ext=MIME_EXT[contentType]
    if(!ext) return send(req,res,400,{error:'Choose a JPG, PNG, WebP or AVIF image.'})
    if(!Number.isSafeInteger(size)||size<1||size>8*1024*1024) return send(req,res,413,{error:'Product images must be 8 MB or smaller.'})
    const account=process.env.R2_ACCOUNT_ID
    const bucket=process.env.R2_BUCKET_NAME
    const accessKey=process.env.R2_ACCESS_KEY_ID
    const secretKey=process.env.R2_SECRET_ACCESS_KEY
    const publicBase=String(process.env.R2_PUBLIC_URL||'').replace(/\/$/,'')
    if(!account||!bucket||!accessKey||!secretKey||!publicBase) throw new Error('Cloudflare R2 storage is not fully configured.')
    const host=account+'.r2.cloudflarestorage.com'
    const key='products/'+String(workspace.id)+'/'+randomUUID()+'.'+ext
    const amzDate=new Date().toISOString().replace(/[:-]|\.\d{3}/g,'')
    const dateStamp=amzDate.slice(0,8)
    const scope=dateStamp+'/auto/s3/aws4_request'
    const canonicalUri='/'+encode(bucket)+'/'+key.split('/').map(encode).join('/')
    const signedHeaders='content-type;host'
    const params:Record<string,string>={'X-Amz-Algorithm':'AWS4-HMAC-SHA256','X-Amz-Credential':accessKey+'/'+scope,'X-Amz-Date':amzDate,'X-Amz-Expires':'300','X-Amz-SignedHeaders':signedHeaders}
    const canonicalQuery=Object.keys(params).sort().map(k=>encode(k)+'='+encode(params[k])).join('&')
    const canonicalHeaders='content-type:'+contentType+'\nhost:'+host+'\n'
    const canonicalRequest=['PUT',canonicalUri,canonicalQuery,canonicalHeaders,signedHeaders,'UNSIGNED-PAYLOAD'].join('\n')
    const canonicalHash=createHash('sha256').update(canonicalRequest,'utf8').digest('hex')
    const stringToSign=['AWS4-HMAC-SHA256',amzDate,scope,canonicalHash].join('\n')
    const signingKey=hmac(hmac(hmac(hmac('AWS4'+secretKey,dateStamp),'auto'),'s3'),'aws4_request')
    const signature=hex(hmac(signingKey,stringToSign))
    const uploadUrl='https://'+host+canonicalUri+'?'+canonicalQuery+'&X-Amz-Signature='+signature
    const publicUrl=publicBase+'/'+key.split('/').map(encode).join('/')
    return send(req,res,200,{uploadUrl,publicUrl,key,expiresIn:300})
  } catch(error:any) {
    return send(req,res,error.status||500,{error:error.message||'Could not prepare the image upload.'})
  }
}
