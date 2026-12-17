// Run under the build account with the web directory as the working directory.
// Reads package metadata and licence text only. No dependency is executed.
import fs from 'node:fs'
import path from 'node:path'
const read=fp=>fs.readFileSync(fp,'utf8')
const lock=JSON.parse(read('package-lock.json'))
const entries=[]
for (const [dir,spec] of Object.entries(lock.packages)){
  if(!dir||spec.dev||!fs.existsSync(path.join(dir,'package.json')))continue
  if(!/^node_modules\//.test(dir)||dir.includes('..'))throw Error('Invalid package location')
  const meta=JSON.parse(read(path.join(dir,'package.json')))
  if(meta.version!==spec.version)throw Error('Dependency version differs from lockfile')
  const names=fs.readdirSync(dir).filter(n=>/^(?:licen[cs]e|copying|notice)(?:\b|_)/i.test(n)&&fs.statSync(path.join(dir,n)).isFile()).sort()
  if(!names.length)throw Error('Missing license text for '+meta.name)
  const text=names.map(n=>read(path.join(dir,n)).trim()).join('\n\n')
  entries.push(meta.name+' '+meta.version+'  ('+meta.license+')\n'+spec.resolved+'\n\n'+text)
}
process.stdout.write(entries.sort().join('\n\n'+'-'.repeat(72)+'\n\n')+'\n')
