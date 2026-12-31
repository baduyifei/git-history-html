'use strict'
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s))
const data=id=>JSON.parse($('#'+id).textContent)
const records=data('records'), packed=data('assets'), about=data('about')
const byID=new Map(records.map(r=>[r.rev,r])),total=records.length
const pad=n=>String(n).padStart(2,'0'),small=r=>r.short
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const icon=id=>'<svg aria-hidden="true"><use href="#'+id+'"/></svg>'
const shortdate=s=>s.slice(5,10).replace('-','/'), dateTime=s=>s.slice(0,10)+' '+s.slice(11,19)
const reply=r=>r.reply?shortdate(r.reply)+' '+r.reply.slice(-4,-2)+':'+r.reply.slice(-2):r.reply===''?'未列号':''
const copyButton=(type,label)=>'<button class="copy" data-copy="'+type+'">'+icon('copy')+label+'</button>'
const q=$('#q'),tbody=$('#list'),reader=$('#reader'),how=$('#how'),monthPicker=$('#period')
const pageSize=400
let mode='all',up=false,expanded=0,visible=[],limit=pageSize
const ok=(r,m)=>m==='all'||r.dt.startsWith(m)||(m==='later'&&r.backfill)||(m==='quiet'&&r.reply==='')
const normalize=s=>s.normalize('NFKC').toLowerCase().replace(/[\s:/\-.·_]/g,'')
const ext=file=>file.split('.').pop().toLowerCase()
const fileKind=file=>!file?'说明':/^(html?|xhtml)$/.test(ext(file))?'网页':/^(png|webp|avif|gif|jpe?g)$/.test(ext(file))?'图片':/^(md|mdx|txt|rst)$/.test(ext(file))?'说明':'代码'
records.forEach(r=>{
 r.kind=fileKind(Object.keys(r.files)[0])
 r.search=normalize([r.rev,r.subject,r.author,r.committer,dateTime(r.dt),dateTime(r.authored),shortdate(r.dt),r.reply,reply(r),r.stage,pad(r.i),r.kind,r.backfill,r.changes.flatMap(c=>c.slice(1)).join('|'),Object.keys(r.files).join('|')].join('|'))
})
function details(r){
 const labels={M:'修改',A:'新增',D:'删除',R:'重命名',C:'复制',T:'类型变更'}
 const names=r.changes.map(([type,name,old])=>'<li>'+(old?esc(old)+' → ':'')+esc(name)+'<span>'+(labels[type]||'变更')+'</span></li>').join('')
 const parents=r.parents.map(id=>byID.has(id)?'<button data-jump="'+byID.get(id).i+'" class="rev">'+small(byID.get(id))+'</button>':'<code>'+esc(id)+'</code>（不在本地范围内）').join('　')
 const notice=s=>'<p class="note">'+s+'</p>'
 const author=esc(r.author),committer=esc(r.committer)
 return '<tr class="extra"><td colspan="'+(about.hasReply?6:5)+'"><div class="more">'+
 '<section><h2>完整提交编号</h2><p><code>'+r.rev+'</code></p>'+
 notice('父提交　'+(parents||'无，根提交'))+
 notice('作者　'+author+'　'+dateTime(r.authored)+' +08:00')+
 notice('提交时间　'+dateTime(r.dt)+' +08:00'+(author!==committer?'　'+committer:''))+
 (r.reply!==undefined?notice('回复标记　'+(r.reply?'('+esc(r.reply)+')':'当时的回复未列出该编号')):'')+
 (r.seen||r.backfill?notice(esc(r.backfill||'')+(r.seen?'对话首次记录此编号的时间为 '+dateTime(r.seen)+'。':'')):'')+
 '<div class="actions">'+copyButton('sha','复制完整编号')+copyButton('show','复制查看命令')+
 (r.github?'<a href="'+esc(r.github)+'" rel="noreferrer noopener" target="_blank">在 GitHub 查看 ↗</a>':'')+'</div></section>'+
 '<section><h2>'+(r.stage?esc(r.stage)+'　·　':'')+(r.boundary?'浅克隆边界':r.changes.length+' 个变动文件')+(r.parents.length>1&&!r.boundary?'（与首个父提交相比）':'')+'</h2><ul class="files">'+names+'</ul>'+(r.reason?notice(esc(r.reason)):'')+'</section></div></td></tr>'
}
function render(){
 const queries=q.value.trim().split(/\s+/).map(normalize).filter(Boolean)
 visible=records.filter(r=>ok(r,mode)&&queries.every(t=>r.search.includes(t)))
 if(!up)visible.reverse()
 $$('.filters button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.filter===mode))
 if(monthPicker)monthPicker.value=/^\d{4}-/.test(mode)?mode:''
 $('#sort').textContent='提交时间 '+(up?'↑':'↓')
 $('#sort').parentNode.setAttribute('aria-sort',up?'ascending':'descending')
 if(expanded)limit=Math.max(limit,visible.findIndex(r=>r.i===expanded)+1)
 tbody.innerHTML=visible.slice(0,limit).map(r=>{
  const on=expanded===r.i,id=small(r)
  return '<tr class="summary'+(on?' on':'')+'" id="row-'+id+'" data-idx="'+r.i+'"><td class="seq">'+pad(r.i)+'</td>'+
  '<td><time datetime="'+r.dt+'" title="'+dateTime(r.dt)+' UTC+8"><span class="month">'+(about.multiYear?r.dt.slice(2,4)+'/':'')+shortdate(r.dt)+'</span>'+r.dt.slice(11,19)+'</time></td>'+
  '<td><button class="rev" aria-expanded="'+on+'" aria-label="查看提交 '+id+'">'+id+'</button></td>'+
  '<td><button class="rowTitle" aria-expanded="'+on+'">'+icon('next')+'<span>'+esc(r.subject||'（无提交说明）')+'</span></button></td>'+
  (about.hasReply?'<td class="reply"><span class="'+(r.reply?'stamp':'none')+'">'+esc(reply(r))+'</span></td>':'')+
  '<td><button class="preview" aria-label="预览第 '+r.i+' 次提交的'+r.kind+'">'+icon('eye')+r.kind+'</button></td></tr>'+(on?details(r):'')
 }).join('')
 $('#empty').hidden=!!visible.length
 $('#reset').hidden=!total
 $('#status').textContent='显示 '+Math.min(limit,visible.length)+' / '+total+' 条'
 $('#expandList').hidden=visible.length<=limit
 $('#expandList').textContent='显示更多提交　'+Math.min(limit,visible.length)+' / '+visible.length
}
$('#expandList').onclick=()=>{limit+=pageSize;render()}
if(monthPicker)monthPicker.onchange=()=>setMode(monthPicker.value||'all')
function topList(){if($('.tools').getBoundingClientRect().top<0.5)window.scrollTo(0,$('.hero').offsetTop+$('.hero').offsetHeight)}
function setMode(m,clear=true){
 mode=m;expanded=0;limit=pageSize
 if(clear)q.value=''
 clearHash();render();topList()
}
function clearHash(){if(location.hash)try{history.replaceState(null,'',location.href.split('#')[0])}catch{}}
function showRow(i,jump=false,focus=''){
 const r=records[i-1];if(!r)return
 if(jump){q.value='';mode='all';limit=pageSize}
 expanded=jump||expanded!==i?i:0
 render()
 if(expanded){try{history.replaceState(null,'','#'+small(r))}catch{}}else clearHash()
 const row=$('#row-'+small(r))
 if(!row)return
 if(focus)row.querySelector(focus).focus({preventScroll:true})
 if(expanded&&(jump||row.getBoundingClientRect().bottom>window.innerHeight-210))row.scrollIntoView({block:'start'})
}
function fromHash(){
 const code=location.hash.slice(1)
 const found=records.filter(o=>o.rev.startsWith(code))
 const r=code.length>=7&&found.length===1&&found[0]
 if(r)showRow(r.i,true)
}
const size=()=>{
 const h=$('.tools').getBoundingClientRect().height
 document.documentElement.style.setProperty('--offset',h+'px')
 document.documentElement.style.scrollPaddingTop=(h+($('thead').getBoundingClientRect().height||0)+3)+'px'
}
new ResizeObserver(size).observe($('.tools'))
$('.filters').onclick=e=>{const b=e.target.closest('button');if(b)setMode(b.dataset.filter)}
q.oninput=()=>{expanded=0;limit=pageSize;clearHash();render();topList()}
$('#sort').onclick=()=>{up=!up;render();topList()}
$('#back').onclick=()=>window.scrollTo(0,0)
$('#reset').onclick=()=>setMode('all')
$('#help').onclick=()=>how.showModal()
for(const modal of [how,reader]){
 modal.querySelector('.close').onclick=()=>modal.close()
 modal.addEventListener('click',e=>{if(e.target===modal){const b=modal.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)modal.close()}})
}
async function copy(text,b){
 let copied=false
 try{await navigator.clipboard.writeText(text);copied=true}catch{}
 if(!copied){
  const temp=document.createElement('textarea')
  temp.value=text;temp.style.cssText='position:fixed;top:0;left:0;opacity:0'
  ;(b.closest('dialog')||document.body).append(temp)
  temp.select();try{copied=document.execCommand('copy')}catch{}temp.remove();b.focus({preventScroll:true})
 }
 if(!copied){window.prompt('请按 ⌘C 复制',text);return}
 const original=b.innerHTML
 b.disabled=true;b.textContent='已复制'
 setTimeout(()=>{b.disabled=false;b.innerHTML=original},1050)
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button'),tr=e.target.closest('.summary')
 if(b?.dataset.jump)return showRow(+b.dataset.jump,true)
 if(b?.dataset.source)return copy(document.getElementById(b.dataset.source).textContent,b)
 if(b?.dataset.copy){const r=records[expanded-1];return copy(b.dataset.copy==='sha'?r.rev:about.git+'show --stat '+r.rev,b)}
 if(!tr)return
 const n=+tr.dataset.idx
 if(b?.classList.contains('preview'))return view(n)
 if(!window.getSelection()?.toString()||b)showRow(n,false,b?.classList.contains('rev')?'.rev':'.rowTitle')
})
render();size();fromHash()
window.addEventListener('hashchange',fromHash)

const source=$('#viewSource')
function inert(html){
 const t=document.createElement('template')
 t.innerHTML=html
 t.content.querySelectorAll('script,meta,link,base,iframe,frame,object,embed,template,portal,form,svg,math,noscript').forEach(n=>n.remove())
 for(const n of t.content.querySelectorAll('*'))for(const a of Array.from(n.attributes)){
  if(!/^(class|id|title|lang|dir|style|width|height|colspan|rowspan|alt|role|open)$/.test(a.name)&&
     !(n.localName==='img'&&a.name==='src'&&/^data:image\/(png|gif|jpe?g|webp|avif);base64,/i.test(a.value)))n.removeAttribute(a.name)
 }
 return t.innerHTML
}
function frame(html,title,live,query,hash){
 const f=document.createElement('iframe')
 f.setAttribute('sandbox',live?'allow-scripts allow-downloads':'')
 f.referrerPolicy='no-referrer';f.title=title
 const csp='<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src '+(live?"'unsafe-inline'":"'none'")+'; style-src \'unsafe-inline\'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src \'none\'; frame-src \'none\'; form-action \'none\'; base-uri \'none\'">'
 const hook='<scr'+'ipt>document.addEventListener("click",function(e){const a=e.target.closest("a[href]");if(!a)return;const h=a.getAttribute("href");if(!h||h.startsWith("#")||(a.hasAttribute("download")&&/^(data:|blob:)/.test(h)))return;e.preventDefault();parent.postMessage({localHistoryFile:h},"*")},true)</scr'+'ipt>'
 if(live&&query==='?theme=dark')html=html.replace('new URLSearchParams(location.search)',"new URLSearchParams('?theme=dark')")
 const body=live?html.replace(/^\s*<!doctype html>/i,''):inert(html)
 activeURL=URL.createObjectURL(new Blob(['<!doctype html>',csp,live?hook:'',body],{type:'text/html;charset=utf-8'}))
 f.src=activeURL+hash
 return f
}
let seq=0,current=0,activeURL='',download=null
const stage=$('#stage'),pick=$('#file')
function clean(){
 if(activeURL)URL.revokeObjectURL(activeURL)
 activeURL='';download=null;stage.replaceChildren();source.hidden=true
}
async function unpack(id){
 const b=Uint8Array.from(atob(packed[id]),s=>s.charCodeAt(0))
 const stream=new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))
 return await new Response(stream).arrayBuffer()
}
function note(txt){const p=document.createElement('p');p.textContent=txt;stage.replaceChildren(p)}
async function view(n,file='',hash='',query='',asText=false){
 const r=records[n-1]
 if(!r)return
 current=n
 const ticket=++seq;clean()
 const names=Object.keys(r.files)
 if(!names.includes(file))file=names[0]
 pick.replaceChildren(...names.map(k=>new Option(k.split('/').pop(),k)))
 pick.hidden=!names.length
 if(file){pick.value=file;pick.title=file}
 $('#which').textContent=pad(n)+' / '+total
 $('#abbrev').textContent=small(r)
 $('#when').textContent=dateTime(r.dt)
 $('#prev').disabled=n===1;$('#nextItem').disabled=n===records.length
 $('#save').disabled=true;$('#save').textContent='保存原文件'
 if(!reader.open)reader.showModal()
 if(!file){note(r.reason);return}
 note('正在读取本地快照…')
 try{
  const bytes=await unpack(r.files[file])
  if(ticket!==seq||!reader.open)return
  const kind=fileKind(file),type=ext(file), title=file.split('/').pop()
  const mime=kind==='网页'?'text/html;charset=utf-8':kind==='图片'?'image/'+(type==='jpg'?'jpeg':type):'text/plain;charset=utf-8'
  download={content:new Blob([bytes],{type:mime}),name:small(r)+'-'+title.replace(/[\x00-\x1f\\/:]/g,'_')}
  $('#save').disabled=false
  let el
  if(kind==='网页'){
   source.hidden=false;source.textContent=asText?'查看网页':'查看源码'
   source.onclick=()=>view(n,file,hash,query,!asText)
  }
  if(kind==='网页'&&!asText){
   const html=new TextDecoder().decode(bytes),live=about.preview.interactive.includes(r.files[file])
   el=frame(html,title+' · '+small(r),live,query,hash)
   if(!live&&/<script\b|<link\b/i.test(html)){
    const hint=document.createElement('p')
    hint.textContent='静态预览只显示内嵌样式和内容。需要脚本或外部资源时，请查看源码。'
    hint.style.cssText='margin:8px 16px;font-size:12px;color:var(--muted)'
    stage.replaceChildren(hint,el);stage.scrollTop=0;return
   }
  }else if(kind==='图片'){
   el=document.createElement('img');el.alt=r.subject
   activeURL=URL.createObjectURL(download.content)
   el.src=activeURL;el.onclick=()=>el.classList.toggle('zoom')
  }else{
   el=document.createElement('pre')
   el.textContent=new TextDecoder().decode(bytes)
  }
  stage.replaceChildren(el);stage.scrollTop=0
 }catch(e){if(ticket===seq)note('当前浏览器无法解压预览。请用新版 Chrome 打开本清单，或复制这条记录的 Git 查看命令。')}
}
window.addEventListener('message',e=>{
 if(!reader.open||e.source!==stage.querySelector('iframe')?.contentWindow)return
 const href=e.data?.localHistoryFile
 if(!e.source||typeof href!=='string'||/^(?:[a-z]+:|[\\/])/i.test(href))return
 try{
  const u=new URL(href,'https://local.invalid/'+pick.value.split('/').map(encodeURIComponent).join('/'))
  const name=decodeURIComponent(u.pathname.slice(1))
  if(u.origin==='https://local.invalid'&&Object.hasOwn(records[current-1].files,name))view(current,name,u.hash,u.search)
 }catch{}
})
pick.onchange=()=>view(current,pick.value)
$('#prev').onclick=()=>view(current-1)
$('#nextItem').onclick=()=>view(current+1)
$('#save').onclick=()=>{
 if(!download)return
 const a=document.createElement('a'),url=URL.createObjectURL(download.content)
 a.href=url;a.download=download.name;document.body.append(a);a.click();a.remove()
 setTimeout(()=>URL.revokeObjectURL(url),30000)
}
reader.onclose=()=>{seq++;clean()}
