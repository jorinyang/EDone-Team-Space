import {defineConfig} from 'vite'
import {brotliCompressSync,constants,gzipSync} from 'node:zlib'

const precompress={
  name:'edone-static-compression',
  apply:'build',
  generateBundle:{order:'post',handler(_,bundle){
    for(const out of Object.values(bundle)){
      if(!/^assets\/[^/]+\.(js|css)$/.test(out.fileName))continue
      const body=Buffer.from(out.type==='chunk'?out.code:out.source)
      if(body.length<2048)continue
      for(const [suffix,source] of [
        ['br',brotliCompressSync(body,{params:{[constants.BROTLI_PARAM_QUALITY]:9}})],
        ['gz',gzipSync(body,{level:9})],
      ])this.emitFile({type:'asset',fileName:out.fileName+'.'+suffix,source})
    }
  }}
}

// Individual icon modules can otherwise generate dozens of tiny round trips.
export default defineConfig({
  plugins:[precompress],
  build:{
    manifest:'routes.json',
    rollupOptions:{
      output:{
        manualChunks(id){
          if(id.includes('/node_modules/lucide-react/'))return 'icons'
        },
        onlyExplicitManualChunks:true
      }
    }
  }
})
