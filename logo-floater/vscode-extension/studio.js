const fs=require('fs'),path=require('path')
function design(name,sub,style,i){
 const patterns=[
 [['车道 A',[[12,198],[139,32],[180,32],[102,198]]],['车道 B',[[126,198],[190,32],[210,32],[217,198]]],['速度线',[[10,103],[79,103],[60,128],[0,128]]],['速度线',[[54,53],[119,53],[101,78],[36,78]]]],
 [['山峰',[[12,193],[112,33],[149,94],[124,131],[111,108],[59,193]]],['远山',[[76,193],[172,60],[226,193],[184,193],[163,138],[127,193]]],['日光',[[46,33],[77,33],[56,64],[25,64]]]],
 [['塔楼',[[24,193],[24,83],[70,57],[70,193]]],['塔楼',[[83,193],[83,52],[136,22],[136,193]]],['塔楼',[[149,193],[149,70],[200,96],[200,193]]]],
 [['叶片',[[105,198],[42,162],[15,73],[82,98],[110,150]]],['新芽',[[121,190],[121,101],[162,54],[221,25],[204,120]]],['叶脉',[[116,200],[187,90],[139,202]]]],
 [['折角',[[16,115],[111,20],[208,115],[149,115],[111,78],[74,115]]],['折角',[[16,130],[74,130],[111,167],[149,130],[208,130],[111,222]]],['核心',[[85,122],[111,97],[137,122],[111,147]]]]
 ]
 const key=name+' '+style
 const start=/汽车|运输|物流|速度|auto/i.test(key)?0:/旅游|山|户外/.test(key)?1:/地产|建筑/.test(key)?2:/绿色|生态|茶|农业/.test(key)?3:4
 const palettes=[['103968','0098CF','E44B36'],['174E44','299B78','EDAD38'],['242632','B68A47','EDBB63'],['392581','7760D9','ED6189'],['751D26','D03B32','F39B41']]
 const base=/绿|自然|生态/.test(style)?1:/金|高端|黑/.test(style)?2:/紫/.test(style)?3:/红/.test(style)?4:0
 const colors=palettes[(base+(i>=5?i-4:0))%5]
 const parts=patterns[(start+i)%5].map(([label,points],j)=>({label,points,color:colors[j%3]}))
 for(const [value,y,cap,c] of [[name,sub?143:166,134,0],[sub,207,42,1]]){
 if(value)parts.push({label:value,value,x:244,y,size:Math.min(cap,Math.floor(626/Array.from(value).length)),color:colors[c]})
 }
 return parts
}
function svg(parts){
 const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
 return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 240" width="900" height="240">'+parts.map(p=>p.points?
 '<polygon fill="#'+p.color+'" points="'+p.points.join(' ')+'"/>':
 '<text font-family="Microsoft YaHei,sans-serif" font-weight="700" font-size="'+p.size+'" fill="#'+p.color+'" x="'+p.x+'" y="'+p.y+'">'+escape(p.value)+'</text>').join('')+'</svg>'
}
function renderFiles(parts) {
  function canvas() {
    const c = document.createElement('canvas')
    c.width = 900
    c.height = 240
    return c
  }
  const merged = canvas()
  const children = parts.map((p,i) => {
    const layer = canvas(), ctx = layer.getContext('2d')
    const item = {name:p.label, canvas:layer}
    ctx.fillStyle = '#' + p.color
    if (p.points) {
      ctx.beginPath()
      for (const [x,y] of p.points) ctx.lineTo(x,y)
      ctx.closePath()
      ctx.fill()
      item.name = (i+1)+' · '+p.label
    } else {
      const title = p.y !== 207
      item.name = (title?'品牌名 · ':'副标题 · ')+p.value
      ctx.font = 'bold '+p.size+'px "Microsoft YaHei",sans-serif'
      ctx.fillText(p.value,p.x,p.y)
      const [r,g,b] = p.color.match(/../g).map(v=>parseInt(v,16))
      item.text = {text:p.value, transform:[1,0,0,1,p.x,p.y],
        style:{font:{name:'MicrosoftYaHei-Bold'},fontSize:p.size,fillColor:{r,g,b}}}
    }
    merged.getContext('2d').drawImage(layer,0,0)
    return item
  })
  const psd = window.agPsd.writePsd({width:900,height:240,canvas:merged,children},{trimImageData:true})
  return {psd,png:merged.toDataURL('image/png').split(',')[1]}
}

function save(dir,parts,files){
  const vector = svg(parts)
  if(!files)return fs.writeFileSync(path.join(dir,'logo.svg'),vector,{flag:'wx'})
  const psd = Buffer.from(files.psd), png = Buffer.from(files.png,'base64')
  if(psd.toString('ascii',0,4)!=='8BPS'||png.toString('ascii',1,4)!=='PNG')throw Error('文件格式异常')
  fs.writeFileSync(path.join(dir,'logo.svg'),vector,{flag:'wx'})
  fs.writeFileSync(path.join(dir,'logo.psd'),psd,{flag:'wx'})
  fs.writeFileSync(path.join(dir,'logo.png'),png,{flag:'wx'})
}
function open(seed){
 const v=require('vscode'),w=v.window,p=w.createWebviewPanel('logoStudio','分层 Logo',v.ViewColumn.Active,{enableScripts:true,retainContextWhenHidden:true,localResourceRoots:[]})
 const nonce=require('crypto').randomBytes(16).toString('hex')
 const bundle=fs.readFileSync(require.resolve('ag-psd/dist/bundle.js'),'utf8').replace(/<\/script/gi,'<\\/script')
 p.webview.html=`<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'nonce-${nonce}'">
 <style>body{max-width:970px;margin:36px auto}input,button{background:var(--vscode-input-background,#333);color:inherit;border:0;padding:11px;margin:4px;border-radius:6px}button{cursor:pointer;background:#1463bc;color:white}main{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:20px 0}svg{background:white;width:94%;height:auto;padding:3%;border-radius:10px;cursor:pointer}svg.active{outline:4px solid #249cff}</style>
 <h2>品牌设计 / 分层导出</h2><input id="brand" maxlength="32" placeholder="品牌名称"><input id="sub" maxlength="48" placeholder="副标题（可选）"><input id="styleText" placeholder="汽车、生态、高端金、红色…"><main></main>
 <button id="ps">导出 PSD + PNG + SVG</button><button id="vector">仅 SVG</button> 离线生成 · 无需启动 Photoshop · 图形分层，文字可编辑 <p id="status"></p>
 <script nonce="${nonce}">${bundle}</script><script nonce="${nonce}">${renderFiles.toString()} ${design.toString()} ${svg.toString()}
 const api=acquireVsCodeApi(),inputs=[...document.querySelectorAll('input')],main=document.querySelector('main')
 let idx=0
 function values(){return inputs.map(x=>x.value.trim())}
 function draw(){main.innerHTML='';for(let j=0;j<8;j++){main.insertAdjacentHTML('beforeend',svg(design(...values(),j)));const el=main.lastChild;el.classList.toggle('active',idx===j);el.onclick=()=>{idx=j;draw()}}}
 inputs.forEach(x=>x.oninput=draw)
 window.onmessage=e=>{inputs[0].value=e.data;draw()}
 function send(ps){
   const status=document.querySelector('#status'),args=values()
   if(!args[0]){status.textContent='请先输入品牌名称';return}
   try{
     const files=ps?renderFiles(design(...args,idx)):null
     api.postMessage({values:args,idx,ps,files})
     status.textContent=''
   }catch(e){status.textContent='生成失败：'+e.message}
 }
 document.querySelector('#ps').onclick=()=>send(true)
 document.querySelector('#vector').onclick=()=>send(false)
 api.postMessage({ready:true});draw()</script>`
 p.webview.onDidReceiveMessage(async m=>{
 if(m.ready)return p.webview.postMessage(typeof seed==='string'?seed:'')
 const [name,sub,style]=m.values
 if(!name||name.length>32||sub.length>48||!Number.isInteger(m.idx)||m.idx<0||m.idx>7)return w.showErrorMessage('请填写品牌名称并选择方案')
 const pick=await w.showOpenDialog({canSelectFiles:false,canSelectFolders:true,openLabel:'选择保存位置（新建子目录）'})
 if(!pick?.length)return
 let dir
 try{
 if(m.ps && !m.files)throw Error('未收到分层文件')
 dir=fs.mkdtempSync(path.join(pick[0].fsPath,'Logo-'))
 save(dir,design(name,sub,style,m.idx),m.ps?m.files:null)
 const pickAction=await w.showInformationMessage('已生成 '+dir,'显示文件');if(pickAction)await v.commands.executeCommand('revealFileInOS',v.Uri.file(path.join(dir,m.ps?'logo.psd':'logo.svg')))
 }catch(e){w.showErrorMessage('导出失败，'+e.message+(dir?'。请检查 '+dir:''))}
 })
}
module.exports={open,design,svg,save}
