const fs=require('fs'), os=require('os'), path=require('path'), assert=require('node:assert/strict')
const {pathToFileURL}=require('url')
const {execFileSync}=require('child_process')
const studio=require('./studio')
const edge=path.join(process.env['ProgramFiles(x86)'],'Microsoft','Edge','Application','msedge.exe')
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'logo-test-'))
function run(html, tag) {
  const file=path.join(tmp,tag+'.html')
  fs.writeFileSync(file,html)
  const dom=execFileSync(edge,['--headless=new','--disable-gpu','--no-first-run','--dump-dom',
    '--user-data-dir='+path.join(tmp,tag),pathToFileURL(file).href],
    {encoding:'utf8',timeout:30000,windowsHide:true,maxBuffer:8000000,stdio:['ignore','pipe','pipe']})
  assert.ok(dom.includes('data-passed="yes"'), tag+' rendering failed: '+dom.slice(-280))
  console.log('PASS',tag)
}
try {
  const html=fs.readFileSync(path.join(__dirname,'../logo-studio.html'),'utf8')
  run(html.replace('</body>',`<script>
    if (current.length!==12 || $('style').length!==17 || $('icon').length!==105 || $('palette').length!==43) throw Error('menu')
    window.pywebview={api:{close_window(){}}}
    window.dispatchEvent(new Event('pywebviewready'))
    if ($('grid').children.length!==6) throw Error('cards')
    $('name').value='A & <B>'
    render()
    $('name').value='other'
    openDetail(current[2])
    if ($('grid').querySelector('b').textContent==='A & <B>' &&
        generateLogo({...renderedBrief,seed:sel.seed}).svg===sel.svg) document.body.dataset.passed='yes'
  </script></body>`),'generator')
  const webview={onDidReceiveMessage(){}}
  const Module=require('module'), load=Module._load
  Module._load=function(name,...args) {
    return name==='vscode'?{ViewColumn:{},window:{createWebviewPanel:()=>({webview})}}:load.call(this,name,...args)
  }
  try {studio.open()} finally {Module._load=load}
  const page=webview.html.replace('const api=acquireVsCodeApi()',`const api={postMessage(m){
    if(m.files) {
      const bytes = new Uint8Array(m.files.psd)
      const doc = window.agPsd.readPsd(bytes,{skipLayerImageData:true,skipCompositeImageData:true})
      if(doc.children.some(c=>c.text?.text==='山河') && m.files.png.startsWith('iVBOR'))
        document.body.dataset.passed='yes'
    }
  }}`).replace('api.postMessage({ready:true});draw()', "inputs[0].value='山河';draw();send(true)")
  run('<meta charset="utf-8">'+page,'layers')
  const parts=studio.design('A&B','','',0)
  assert.throws(()=>studio.save(tmp,parts,{psd:[0],png:''}))
  assert.ok(!fs.existsSync(path.join(tmp,'logo.svg')))
  studio.save(tmp,parts)
  assert.ok(fs.readFileSync(path.join(tmp,'logo.svg'),'utf8').includes('A&amp;B'))
  console.log('PASS export')
} finally {
  fs.rmSync(tmp,{recursive:true,force:true,maxRetries:5,retryDelay:200})
}
