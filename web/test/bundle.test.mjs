import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync, readFileSync, readdirSync, statSync} from 'node:fs'
import {join} from 'node:path'

const root = 'dist'
const html = readFileSync(join(root,'index.html'),'utf8')
const assets = readdirSync(join(root,'assets'), {recursive:true})
test('published shell references hashed, local files and no transient dev server',()=>{
  assert.match(html, /<html lang="zh-CN">/)
  assert.match(html, /noindex,nofollow/)
  assert.match(html, /<title>EDone Team Space<\/title>/)
  assert.match(html, /<div id="root">\s*<main id="edone-bootstrap">/)
  assert.match(html, /<a href="">重新加载<\/a>/)
  assert.match(html, /<noscript>.*JavaScript.*<\/noscript>/)
  assert.doesNotMatch(html, /localhost|\/src\/main|<script(?:\s[^>]*)?>\s*[^<\s]/)
  const urls = [...html.matchAll(/(?:src|href)="([^"]+)"/g)].map(x=>x[1])
  assert.ok(urls.some(url=>url.endsWith('.js')))
  assert.ok(urls.some(url=>url.endsWith('.css')))
  for(const url of urls) {
    assert.match(url,/^\/(?:assets\/[\w.-]+-[\w-]{6,}\.(?:css|js)|brand\/mark\.svg)$/)
    assert.ok(statSync(join(root,url)).size>0)
  }
})
test('brand images work without remote scripts or fonts',()=>{
  for (const name of ['mark']){
    const svg=readFileSync(join(root,'brand',name+'.svg'),'utf8')
    assert.match(svg,/<svg\b/)
    assert.match(svg,/viewBox=/)
    assert.doesNotMatch(svg,/<(?:script|foreignObject|text|image)\b|(?:href|src)="https?:/i)
  }
})
test('no source maps, deployment credentials, external styles or leaked source data',()=>{
  assert.ok(assets.length>1 && !assets.some(x=>x.endsWith('.map')))
  for(const file of assets.filter(x=>/\.(js|css)$/.test(x))){
    const body=readFileSync(join(root,'assets',file),'utf8')
    assert.doesNotMatch(body, /(?:DING_SECRET|DING_ADMIN|BEGIN (?:RSA |OPENSSH )?PRIVATE KEY|LTAI[A-Za-z0-9]{16,}|ed_[A-Za-z0-9_-]{43}\b|\/srv\/edone\/(?:state|blobs|evidence))/)
    if (file.endsWith('.css')) assert.doesNotMatch(body, /@import\s+|url\(["']?https?:/i)
  }
  assert.ok(!existsSync(join(root,'.env')))
})
