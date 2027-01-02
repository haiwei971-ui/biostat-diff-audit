"use strict";
const $=s=>document.querySelector(s), root=$("#root"), modal=$("#modal"), notice=$("#notice");
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function fmt(n){
 if(n==null)return "—";
 const [whole,frac]=String(n).split(".");
 return whole.replace(/\B(?=(\d{3})+(?!\d))/g,",")+(frac?"."+frac:"");
}
const pct=v=>v==null?"—":parseFloat(v)+"%";
const paths={home:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
upload:"M12 16V3m-6 6 6-6 6 6M3 15v6h18v-6",risk:"M12 3 2 21h20L12 3zM12 10v4m0 3v.5",
review:"M9 5H4v16h16V5h-5M9 3h6v4H9zM8 14l3 3 5-6",users:"M3 21v-2a6 6 0 0 1 12 0v2M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M16 4c5 1 5 6 0 7m1 3q5 1 4 7",
audit:"M5 2h10l4 4v16H5zM9 10h6M9 14h6M9 18h4",export:"M12 3v13m-6-6 6 6 6-6M3 15v6h18v-6",
chart:"M4 3v17h17M8 15v-4m5 4V6m5 9V9",user:"M4 21a8 8 0 0 1 16 0M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
close:"M5 5l14 14M5 19 19 5",exit:"M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5"};
const icon=k=>`<svg aria-hidden="true" class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[k]}"/></svg>`;
const brand=`<div class="brand"><span class="logo"><svg width="26" height="26" viewBox="0 0 26 26" fill="none" stroke="currentColor" stroke-width="3.5"><path d="M5 3v20M21 3v20M5 13h6l3-4 3 4h4"/></svg></span><div><strong>Harvey</strong><small>BIOSTAT REVIEW</small></div></div>`;
const roles={admin:"管理员",reviewer:"复核员",auditor:"审计员",analyst:"采购分析员"};
const sections={home:"采购总览",upload:"导入与映射",risk:"供应商预警",review:"双人复核",users:"账号权限",audit:"审计日志"};
const states={confirmed:"确认问题",cleared:"排除问题",pending:"待复核",conflict:"意见冲突",follow_up:"待跟进"};
const roleNames={orders:"采购订单",receipts:"收货记录",invoices:"发票明细"};
const statusChip=s=>chip(states[s],({confirmed:1,cleared:0,conflict:3,follow_up:2})[s]??"");
const chip=(t,c="")=>`<span class="chip c${c}">${esc(t)}</span>`;
const btn=(a,t,c="",key="")=>`<button type="button" class="${c}" data-a="${a}" data-key="${esc(key)}">${t}</button>`;
const field=(title,name,extra="",type="text")=>`<label>${title}<input type="${type}" name="${name}" ${extra}></label>`;
const options=(entries,sel)=>entries.map(([k,v])=>`<option value="${esc(k)}" ${String(k)===String(sel)?"selected":""}>${esc(v)}</option>`).join("");
const select=(title,name,entries,sel)=>`<label>${title}<select name="${name}" required>${options(entries,sel)}</select></label>`;
const table=(headers,rows,empty="暂无记录")=>rows.length?`<div class="scroll"><table><thead><tr>${headers.map(k=>`<th>${k}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${x??"—"}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`:`<div class="empty">${empty}</div>`;
const panel=(title,body,right="")=>`<section class="panel"><div class="between"><h2>${title}</h2>${right}</div>${body}</section>`;
const pass=(title,name="password",auto="new-password")=>field(title,name,`required minlength="12" maxlength="128" autocomplete="${auto}"`,"password");
const nameField=field("账号","name",'required minlength="3" maxlength="40" autocomplete="username" placeholder="英文开头，3 至 40 位"');
const submit=t=>`<button class="primary" type="submit">${t}</button>`;
const form=(action,content,text)=>`<form class="stack" data-form="${action}">${content}<div class="error" hidden></div>${submit(text)}</form>`;
const batchNo=n=>"B"+String(n).padStart(4,"0");
const fixedDate=x=>new Date(x).toLocaleString("zh-CN",{hour12:false});
let me,batches=[],batch,report,actions,review,screen="home",version,flashTimer,templates=[],accounts=[],logs;
let page=0,filter="all",query="",draft={},busy=false;
let idle;
function armLock(){
 clearTimeout(idle);
 idle=setTimeout(()=>{if(me){clearUser();login(false);toast("会话已超时，请重新登录")}},1800000)
}
let setupKey=new URLSearchParams(location.hash.slice(1)).get("setup");
if(location.hash)history.replaceState(null,"","/");
function toast(msg,error=false){
 clearTimeout(flashTimer);notice.className=error?"err":"";notice.textContent=msg;notice.hidden=false;
 flashTimer=setTimeout(()=>notice.hidden=true,4500);
}
async function api(op,data={},download=false){
 const res=await fetch("/api/"+op,{method:"POST",headers:{"Content-Type":"application/json","X-Harvey":"1","X-Actor":me?.name||"-"},body:JSON.stringify(data)});
 if(!res.ok){
  let msg=(await res.json()).error;
  if(res.status===401&&me){clearUser();login(false)}
  throw Error(msg);
 }
 if(op!=="logout")armLock();
 if(!download)return res.json();
 const a=document.createElement("a");a.href=URL.createObjectURL(await res.blob());
 a.download=res.headers.get("Content-Disposition").split('"')[1];a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function clearUser(){clearTimeout(idle);modal.innerHTML="";notice.hidden=true;modal.close();me=batch=report=actions=review=logs=null;draft={};templates=[];accounts=[];batches=[];screen="home";page=0;filter="all";query=""}
function login(setup){
 const forced=me?.change;
 const fields=forced?pass("临时密码","current","current-password")+pass("新密码")+pass("确认新密码","again"):
  nameField+(setup?pass("管理员密码")+pass("确认密码","again"):pass("密码","password","current-password"));
 const title=forced?"修改临时密码":setup?"创建本机管理员":"登录工作台";
 root.innerHTML=`<div class="auth"><section class="hero">${brand}
 <div><div class="kicker">PROCUREMENT CONTROL</div><h1>采购复核工作台</h1><p>从三单匹配、供应商预警到双人复核，逐项追溯数据来源与判断依据。</p>
 <svg aria-hidden="true" class="wide" viewBox="0 0 420 140" fill="none"><path stroke="#ffffff20" d="M0 35H420M0 70H420M0 105H420M0 139H420"/>
 <path stroke="#609297" stroke-width="2" d="M0 75 70 92 140 62 210 73 280 67 350 29 420 44"/>
 <path stroke="#92ead2" stroke-width="3" d="M0 110 70 72 140 86 210 50 280 62 350 44 420 11"/>
 <circle cx="210" cy="50" r="5" fill="#92ead2"/></svg></div>
 <small>Harvey BioStat Review · v${esc(version)} / 仅限本机</small></section>
 <div class="authbox stack"><div class="kicker">LOCAL WORKSPACE</div><h1>${title}</h1>
 <p>${forced?"新密码至少 12 个字符。修改后其他会话将失效。":setup?"设置至少 12 个字符的密码。首次进入会自动载入合成示例。":"使用管理员为你分配的本机账号。请勿共用账号。"}</p>
 ${setup&&!setupKey?'<p class="hint">请打开程序启动时显示的完整初始化链接。</p>':form(forced?"change":setup?"setup":"login",fields,title)}
 <small>数据存放在本机。试用期间请使用脱敏采购数据。</small>${forced?btn("logout","退出"):""}</div></div>`;
}
function allowed(k){
 if(k==="upload")return ["admin","analyst"].includes(me.role);
 if(k==="users")return me.role==="admin";
 if(k==="audit")return ["admin","auditor"].includes(me.role);
 return true;
}
async function refresh(id=batch?.id){
 batches=await api("list");batch=batches.find(x=>x.id===id)||batches[0];
 if(!batch){report=review=actions=null;return}
 ({report,actions,review}=await api("batch",{id:batch.id}));
}
async function go(k,id=batch?.id,reset=true){
 if(!allowed(k))return;
 if(reset){page=0;filter="all";query=""}
 if(k!=="upload")draft={};
 if(k==="users" || (k==="review"&&me.role==="admin"))accounts=await api("accounts");
 if(k==="audit")logs=await api("audit",{query,offset:page*50,through:page?logs?.through:undefined});
 if(k==="upload")templates=await api("templates");
 if(["review","home","risk"].includes(k))await refresh(id);
 screen=k;render();
}
function render(){
 const relevant=["home","risk","review"].includes(screen);
 const act=relevant&&batch&&me.role!=="reviewer"?btn("export",icon("export")+"导出证据包","primary"):"";
 const nav=Object.keys(sections).filter(allowed).map(k=>btn("nav",icon(k)+sections[k],screen===k?"active":"",k)).join("");
 const sub={upload:"从导出文件建立新批次，保留原始表头与映射版本。",users:"临时密码仅供首次登录使用，修改权限会立即注销相关会话。",audit:"按事件序号倒序排列。查看和导出操作也会记入审计日志。"};
 const title=relevant&&batch?`<div class="inline">${chip(report.synthetic?"合成示例":report.erp.toUpperCase(),report.synthetic?2:0)}
 <span class="sub">截止 ${report.analytics.cutoff}　·　${esc(batch.creator)} 导入　·　${report.purchasing.rows} 组三单</span></div>`:`<p>${sub[screen]||""}</p>`;
 root.innerHTML=`<aside class="side">${brand}<nav>${nav}</nav><div class="bottom"><b>●　仅本机运行</b>试用版 v${esc(version)}<br>数据保存在本机</div></aside>
 <div class="space"><header class="between">${relevant&&batch?`<select id="pick" aria-label="切换批次">${options(batches.map(b=>[b.id,batchNo(b.id)+"　"+b.label]),batch.id)}</select>`:'<b>采购复核工作台</b>'}
 <div class="inline">${icon("user")}<b>${esc(me.name)}</b>${chip(roles[me.role])}${btn("password","改密","text")}${btn("logout",icon("exit")+"退出","text")}</div></header>
 <main><div class="between"><div class="stack"><h1>${sections[screen]}</h1>${title}</div><div class="inline">${btn("refresh","刷新","tiny")}${act}</div></div>
 <div class="stack">${relevant&&!batch?panel("暂无批次",'<p>请管理员分配复核任务，或刷新后重试。</p>'):({home,upload,risk,review:queue,users,audit})[screen]()}</div>
 <footer>仅供辅助复核，不能代替付款审批或电子签名。${relevant&&batch?`<br>批次 SHA-256　${batch.pin}`:""}</footer></main></div>`;
}
function stat(title,n,desc,i,w=false){return `<div class="kpi ${w?"warn":""}"><div class="between">${title}${icon(i)}</div><strong>${n}</strong><div class="sub">${desc}</div></div>`}
function home(){
 const m=report.analytics,d=m.delivery,p=report.purchasing,alerts=report.alerts.filter(a=>!actions[a.id]);
 const kpis=stat("按时收齐率",pct(d.otd_pct),`${d.on_time} / ${d.scored} 行可评分订单`,"chart")+
 stat("逾期未收齐",d.overdue,`另有 ${d.late} 行延迟收齐`,"risk",!!d.overdue)+
 stat("待确认预警",alerts.length,`${m.suppliers.length} 家供应商 · 共 ${report.alerts.length} 条`,"audit")+
 stat("未结复核",review.outstanding,`共 ${report.tasks.length} 项 · ${review.counts.conflict} 项冲突`,"review");
 const suppliers=m.suppliers.slice().sort((a,b)=>b.overdue-a.overdue||b.late-a.late);
 const chart=suppliers.slice(0,6).map(s=>{
  let left=0;const segments=[s.on_time,s.late,s.overdue,s.not_due+s.unknown].map((v,i)=>{
   const x=left;left+=v;
   return `<rect x="${x}" width="${v}" height="1" fill="${["#108578","#efb24f","#d56850","#d3dfe5"][i]}"/>`;
  }).join("");
  return `<div class="chart"><b>${s.supplier}</b><svg class="graph" viewBox="0 0 ${s.lines} 1" preserveAspectRatio="none"><title>准时 ${s.on_time}　迟到 ${s.late}　逾期 ${s.overdue}　未评分 ${s.not_due+s.unknown}</title>${segments}</svg><div><b>${pct(s.otd_pct)}</b><small>${s.on_time} / ${s.scored} 行</small></div></div>`;
 }).join("");
 const riskRows=alerts.slice(0,4).map(a=>`<div class="risk">${level(a)}<div><b>${a.supplier}</b><p>${esc(a.reason)}</p></div></div>`).join("");
 const costs=m.costs.map(c=>[chip(c.currency,1),fmt(p.by_currency[c.currency].billed),fmt(c.compared_spend),fmt(c.reference_value),
 c.reference_lines?`<b class="${+c.net_reference<0?"negative":"positive"}">${fmt(c.net_reference)}</b>`:"—",c.month_pairs?fmt(c.net_month):"—"]);
 const coverage=`<p>${d.unknown} 行信息不足，${d.not_due} 行未到期，均未计入准时率。${m.unassigned_groups} 组未关联唯一订单。${["posting","transaction"].includes(m.receipt_date_basis)?"交期按过账日或交易日估算，请核对实际入库时间。":""}</p>`;
 return `<div class="kpis">${kpis}</div><div class="split">${panel("供应商交付表现",`<div class="legend"><span><i class="dot on"></i>准时</span><span><i class="dot late"></i>迟到</span><span><i class="dot overdue"></i>逾期</span><span><i class="dot uns"></i>未评分</span></div>${chart||'<p>暂无可归属订单</p>'}${coverage}`,btn("nav","全部供应商 →","text","risk"))}
 ${panel("待确认预警",riskRows||'<p class="empty">当前没有待确认的预警</p>',btn("nav","查看全部 →","text","risk"))}</div>
 ${panel("分币种成本对照",table(["币种","可比开票金额","其中有基准的金额","基准金额","基准 − 实际","上月价差影响"],costs)+'<p class="sub">正值表示低于基准。上月价差按当期数量估算，两种口径分开展示。不同币种不汇总。</p>',chip(`${p.comparable_rows} / ${p.rows} 组可比`,0))}
 ${panel("复核进度",`<div class="row">${Object.entries(review.counts).map(([s,n])=>`<span>${statusChip(s)}　<b>${n}</b></span>`).join("")}</div>`,btn("nav","打开复核队列 →","text","review"))}`;
}
const level=a=>chip(["","数据核查","关注","优先处理"][a.level],a.level);
function tabs(entries){return `<div class="tabs">${entries.map(([k,v])=>btn("filter",esc(v),filter===k?"tiny chosen":"tiny",k)).join("")}</div>`}
function pager(more){return `<div class="inline">${page?btn("prev","上一页","tiny"):""}<small>第 ${page+1} 页</small>${more?btn("next","下一页","tiny"):""}</div>`}
function risk(){
 const rules=report.rules,m=report.analytics;
 const all=report.alerts.filter(a=>filter==="all"||(filter==="open"?!actions[a.id]:filter==="done"?actions[a.id]:a.level===+filter));
 const rows=all.slice(page*40,page*40+40).map(a=>{
 const done=actions[a.id];
 return [level(a),`<b>${a.supplier}</b><br><small>首行 ${a.order_row}</small>`,`<div class="wrap">${esc(a.reason)}</div>`,
 done?`<div class="wrap">${chip("已确认",0)} ${esc(done.name)}<p>${esc(done.note)}</p><small>${fixedDate(done.created)}</small></div>`:allowed("upload")?btn("ack","确认并记录","tiny soft",a.id):chip("待确认",2)]
 });
 const suppliers=m.suppliers.map(s=>[s.supplier,s.first_order_row,s.lines,s.scored,pct(s.otd_pct),s.late,s.overdue,s.unknown,s.not_due,s.price_review,s.excluded]);
 return `<div class="hint">出现逾期即优先处理。至少 ${rules.minimum} 行可评分时，准时率低于 ${rules.target}% 触发关注。同一供应商、物料、单位及币种的月均价环比上涨至少 ${rules.rise}% 也会提示。确认预警会保留原记录。</div>`+
 panel(`预警明细 · ${all.length}`,table(["级别","供应商","触发依据","处置记录"],rows)+pager(all.length>(page+1)*40),tabs([["all","全部"],["open","待确认"],["3","优先处理"],["done","已确认"]]))+
 panel("供应商明细",table(["代号","订单首行","订单行","可评分","准时率","迟到","逾期","未知","未到期","价格复核","不可比"],suppliers),'<small>代号仅在本批次有效</small>');
}
const labels={M01:"缺少订单",M02:"订单键重复",M03:"缺少收货记录",M04:"缺少发票",M05:"收货行重复",M06:"发票行重复",M07:"供应商不符",M08:"物料不符",M09:"单位不符",M10:"币种不符",M11:"收货量与订单不符",M12:"开票量与订单不符",M13:"开票量高于收货量",M14:"开票量低于收货量",M15:"开票价高于订单",M16:"开票价低于订单",M17:"订单引用不完整",D01:"延迟收齐",D02:"到期未收齐",D03:"交期无法评分"};
const ruleText=t=>t.rule.split(" · ").map(r=>r+" "+labels[r]).join(" · ");
function queue(){
 const team=review.team, mine=me.role==="reviewer";
 const all=report.tasks.filter(t=>filter==="all"||(filter==="mine"?!review.items[t.id].votes[me.name]:review.items[t.id].status===filter));
 const rows=all.slice(page*40,page*40+40).map(t=>{
 const r=review.items[t.id];const can=mine&&!r.votes[me.name];
 return [t.id,`<div class="wrap"><b>${ruleText(t)}</b><br><small>${esc(t.where)}</small></div>`,mine&&r.votes[me.name]&&r.status==="pending"?chip("已提交 · 待另一人",1):statusChip(r.status),btn("task",can?"独立复核":"查看明细",can?"soft tiny":"tiny",t.id)]
 });
 return panel("复核分配",`<div class="stack"><div class="row">${team.length?team.map(n=>chip(n,1)).join(" + "):"尚未分配复核员"}</div><p>同一任务两人都提交后才会显示双方意见。提交后不可修改，冲突与待跟进项需另行处理。</p></div>`,me.role==="admin"?btn("assign","分配复核员","soft"):"")+
 panel("任务队列 · "+all.length,table(["任务","核查事项及来源行","状态","操作"],rows)+pager(all.length>(page+1)*40),tabs([["all","全部"],...(mine?[["mine","我未提交"]]:[]),["pending","待复核"],["conflict","冲突"],["follow_up","待跟进"]]));
}
function show(title,html){
 modal.innerHTML=`<div class="stack"><div class="between"><h2>${esc(title)}</h2>${btn("close",icon("close")+"关闭","text tiny")}</div>${html}<div class="error" hidden></div></div>`;
 if(!modal.open)modal.showModal();
}
function taskView(id){
 const t=report.tasks.find(x=>x.id===id),g=report.purchasing.groups.find(x=>x.id===t.group_id);
 const r=review.items[id],v=g.variance,q=g.quantities,p=g.performance;
 const votes=Object.entries(r.votes).map(([k,e])=>`<div class="hint wrap"><b>${esc(k)}　${states[e.outcome||e.status]}</b><br>${esc(e.reason)}<br>证据　${esc(e.reference)}${e.owner?`<br>跟进　${esc(e.owner)} · ${esc(e.due)}`:""}<br><small>${fixedDate(e.at)}</small></div>`).join("");
 const input=me.role==="reviewer"&&!r.votes[me.name]?form("vote",`<input type="hidden" name="task" value="${id}">${select("独立结论","outcome",[["","请选择"],["confirmed","确认问题"],["cleared","排除问题"],["follow_up","待跟进"]])}
 <label>判断依据<textarea name="reason" required maxlength="600" placeholder="填写简短依据，不含个人敏感信息"></textarea></label>
 ${field("证据索引","reference",'required maxlength="160" placeholder="例如归档号及单据行号"')}
 <div id="follow" class="grid" hidden>${field("负责人代号","owner",'maxlength="64"')}${field("到期日","due","","date")}</div>
 <small>提交后将锁定这条意见，请检查结论和证据。</small>`,"确认并提交"):"";
 show(id+" · "+states[r.status],`<div><h3>${ruleText(t)}</h3><p>${esc(t.where)}</p>
 ${q.unit?`<p>订单 / 收货 / 开票　${q.ordered} / ${q.received??"—"} / ${q.invoiced??"—"} ${esc(q.unit)}</p>`:""}
 ${v?`<p>订单金额 ${fmt(v.ordered)}　开票金额 ${fmt(v.billed)} ${v.currency}</p>`:""}
 ${p?`<p>承诺日期 ${p.due||"—"}　收齐日期 ${p.filled||"—"}</p>`:""}
 <details><summary>完整行号与核查建议</summary><p>${esc(t.detail)}</p><pre>${esc(JSON.stringify(g.rows))}</pre></details></div>${votes}${input}`);
}
const roleOptions=Object.entries(roles).filter(([k])=>k!=="admin");
function users(){
 const rows=accounts.map(u=>[`<b>${esc(u.name)}</b>`,roles[u.role],!u.enabled?chip("停用",3):u.change?chip("待改密",2):chip("启用",0),
 u.role!=="admin"?btn("access","权限与状态","tiny",u.name)+" "+btn("reset","重置密码","tiny",u.name):"—"]);
 return panel("本机账号",table(["账号","角色","状态","管理"],rows),btn("create","＋ 新增账号","primary"))+
 panel("角色权限",table(["角色","允许操作"],[["管理员","账号与分配、导入、预警、证据导出和审计"],["采购分析员","导入与映射、预警处置、查看复核和导出证据"],["复核员","只能查看分配给自己的批次并独立提交意见"],["审计员","查看批次、复核结果和审计记录，导出证据"]]))+
 '<div class="hint">请为每人分配独立账号。管理员和分析员不能以当前身份提交复核。已绑定复核批次的账号可停用，保留历史角色。</div>';
}
const verbs={admin_created:"创建管理员",demo:"载入示例",setup:"初始化",login:"登录",logout:"退出",change:"修改密码",list:"查看批次列表",accounts:"查看账号",create:"创建账号",access:"变更权限",reset:"重置密码",templates:"查看映射模板",template_saved:"保存模板",inspect:"识别表头",check:"导入预检",import:"导入批次",batch:"查看批次",assign:"复核分配",vote:"提交复核",ack:"确认预警",audit:"查看日志",logfile:"导出日志",export:"导出证据",backup:"备份",restart:"重启注销",request:"请求校验",invalid:"无效操作"};
function audit(){
 const rows=logs.rows.map(r=>[r.seq,fixedDate(r.time),esc(r.actor),esc(verbs[r.action]||r.action)+"<br><small>"+esc(r.action)+"</small>",esc(r.target)||"—",chip(({ok:"成功",denied:"拒绝",failed:"失败",rejected:"拦截"})[r.result]||r.result,r.result==="ok"?0:3),btn("detail","明细","tiny",r.seq)]);
 return panel("审计链校验",`<p>已校验 ${logs.count} 条记录。请将每次导出的末条摘要另存到受控位置。</p><pre>${logs.head}</pre>`,btn("logfile",icon("export")+"导出完整日志","soft"))+
 panel("应用事件",`<form class="row" data-form="search"><label>筛选条件<input name="query" maxlength="100" placeholder="账号、操作、对象或结果" value="${esc(query)}"></label>${submit("查询")}</form>${table(["序号","时间","账号","操作","对象","结果",""],rows)}${pager(logs.more)}`);
}
const fieldNames={po_id:"订单号",po_line:"订单行号",supplier_id:"供应商编码",item_id:"物料编码",po_qty:"订购数量",po_unit_price:"订单单价",po_currency:"订单币种",po_uom:"订单单位",promised_date:"承诺日期",reference_unit_price:"基准单价",receipt_id:"收货单号",receipt_line:"收货行号",received_qty:"收货量",receipt_uom:"收货单位",receipt_date:"收货日期",invoice_id:"发票号",invoice_line:"发票行号",invoice_qty:"开票量",invoice_unit_price:"开票单价",invoice_currency:"发票币种",invoice_uom:"发票单位",invoice_date:"开票日期",entity_id:"法人编码",price_unit_qty:"价格单位数量",price_uom:"价格单位",movement:"移动类型",receipt_year:"收货年度",line_amount:"发票行金额",invoice_year:"发票年度",transaction_type:"交易类型"};
function upload(){
 if(draft.checked){
  const c=draft.checked,p=draft.pending;
  return panel("03　确认并导入",`<div class="stack"><h3>${esc(p.label)} · ${p.profile.toUpperCase()} · ${p.cutoff}</h3>
   ${table(["来源","数据行数"],Object.entries(c.rows).map(([k,n])=>[roleNames[k],n]))}
   <p>准时率 ${pct(c.delivery.otd_pct)}，共 ${c.tasks} 项复核任务、${c.alerts} 条预警。${p.save?"同时将映射保存为 "+esc(p.save)+" 的新版本。":""}</p>
   <pre>${c.pin}</pre><div class="row">${btn("remap","返回检查")}${btn("commit","确认写入本机","primary")}</div></div>`);
 }
 if(draft.headers){
  const d=draft, prev=d.pending, rules=prev?.rules||{target:90,minimum:3,rise:10};
  const roles=Object.entries(d.headers).map(([role,t])=>{
   const src=prev?.mapping[role]||d.template?.mapping[role]||t.hints;
   return `<details open><summary>${roleNames[role]}　·　${t.labels.length} 列</summary><div class="mapgrid">${t.fields.map(k=>{
    const required=t.required.includes(k),missing=src[k]&&!t.labels.includes(src[k]);
    return `<label>${fieldNames[k]||k}${required?" *":""} <small>${k}</small>
    <select name="${role}/${k}" ${required?"required":""}>${options([["",required?"请选择列":"未映射"],...t.labels.map(x=>[x,x])],src[k])}</select>
    ${missing?'<span class="negative">模板列缺失，请重新选择</span>':""}</label>`;
   }).join("")}</div></details>`
  }).join("");
  const rule=(label,k,max)=>field(label,k,`required min="1" max="${max}" step="1" value="${rules[k]}"`,"number");
  return panel("02　检查字段映射",form("check",`<p>带 * 为必填。每列只能使用一次。请核对日期来源和单价口径，保留法人及交易控制字段。SAP 发票须提供行金额或单价。</p>
   ${roles}<h3>本批次预警阈值</h3><div class="thirds">${rule("最低准时率（%）","target",100)}${rule("最少可评分行","minimum",10000)}${rule("月均价涨幅（%）","rise",1000)}</div>
   ${field("保存为映射模板（可选，同名新增版本）","save",`maxlength="48" value="${esc(prev?.save||"")}"`)}
   <label class="check"><input type="checkbox" required>已确认同一法人、唯一订单行及截止范围，映射与价格单位正确</label>`,"预检数据"),btn("restart","重新选文件","tiny"));
 }
 const files=Object.entries(roleNames).map(([k,v])=>field(v,k,'accept=".csv,.tsv,.xlsx" required',"file")).join("");
 return panel("01　选择采购导出文件",form("inspect",`<div class="grid">${field("批次名称","label",'required maxlength="48" placeholder="例如 2026 年 12 月采购"')}${field("截止日期","cutoff","required","date")}</div>
 <div class="grid">${select("复用映射","template",[["new","新建映射"],...templates.map(t=>[t.id,t.label+" · v"+t.revision+" / "+t.profile])])}
 ${select("源格式","profile",[["standard","标准表头 / 自定义"],["sap","SAP 导出"],["oracle","Oracle 导出"]])}</div>
 ${select("导入方式","mode",[["separate","三份文件（CSV / TSV / XLSX）"],["book","一个 XLSX 工作簿，含三张表"]])}
 <div id="separate" class="thirds">${files}</div><div id="book" hidden>${field("含 orders、receipts、invoices 的工作簿","workbook",'accept=".xlsx"',"file")}</div>
 <label class="check"><input type="checkbox" name="comma">文本文件用逗号作小数点</label>
 <div class="hint">每份文件最多 8 MB，每表不超过 10,000 行。文本请使用 UTF-8，Excel 请先粘贴为值。只导入单一法人的脱敏正向采购，提前处理撤销、退货和红字。后台不会连接 ERP。</div>`,"读取表头并匹配"));
}
async function fileData(f){
 if(!f||!f.size||f.size>8000000)throw Error("文件须非空且不超过 8 MB");
 const data=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(",")[1]);r.onerror=()=>reject(Error("无法读取文件"));r.readAsDataURL(f)});
 return {format:f.name.split(".").pop().toLowerCase(),data};
}
async function doForm(kind,p){
 if(["setup","login","change"].includes(kind)){
  if(kind!=="login"&&p.password!==p.again)throw Error("两次输入的密码不一致");
  delete p.again;
  if(kind==="setup")p.key=setupKey;
  me=await api(kind,p);setupKey=null;modal.close();
  if(me.change)return login(false);
  return go("home");
 }
 if(kind==="search"){query=p.query;page=0;return go(screen,undefined,false)}
 if(kind==="inspect"){
  const uploads={};for(const k of p.mode==="book"?["workbook"]:Object.keys(roleNames))uploads[k]=await fileData(p[k]);
  const template=templates.find(t=>t.id===+p.template);
  const base={uploads,cutoff:p.cutoff,label:p.label,profile:p.profile,comma:!!p.comma};
  const headers=await api("inspect",base);draft={base,template,headers};render();return;
 }
 if(kind==="check"){
  const mapping={};
  for(const k of Object.keys(roleNames)){
   mapping[k]={};for(const f of draft.headers[k].fields)if(p[k+"/"+f])mapping[k][f]=p[k+"/"+f];
  }
  const pending={...draft.base,mapping,save:p.save.trim(),rules:{target:+p.target,minimum:+p.minimum,rise:+p.rise}};
  draft.checked=await api("check",pending);draft.pending=pending;render();return;
 }
 if(kind==="access")p.enabled=p.enabled==="1";
 if(["ack","assign","vote"].includes(kind))Object.assign(p,bind());
 await api(kind,p);modal.close();toast("已保存");await go(screen,undefined,false);
}
const bind=()=>({id:batch.id,pin:batch.pin});
async function handle(a,key){
 if(a==="close"){modal.close();return}
 if(a==="nav")return go(key);
 if(a==="refresh"){if(screen==="audit")page=0;return go(screen,undefined,false)}
 if(a==="logout"){await api(a);clearUser();return login(false)}
 if(a==="password")return show("修改密码",form("change",pass("当前密码","current","current-password")+pass("新密码")+pass("确认新密码","again"),"更新密码"));
 if(a==="export"||a==="logfile")return api(a,a==="export"?bind():{},true);
 if(a==="filter"){filter=key;page=0;return render()}
 if(a==="prev"||a==="next"){page=Math.max(0,page+(a==="prev"?-1:1));if(screen==="audit")return go(screen,undefined,false);return render()}
 if(a==="detail"){const r=logs.rows.find(r=>r.seq===+key);return show("审计事件 #"+key,`<pre>${esc(JSON.stringify({...r,detail:JSON.parse(r.detail)},null,2))}</pre>`)}
 if(a==="restart"){draft={};return render()}
 if(a==="remap"){delete draft.checked;return render()}
 if(a==="commit"){const r=await api("import",{...draft.pending,pin:draft.checked.pin});draft={};toast("批次已导入");return go("home",r.id)}
 const hidden=`<input type="hidden" name="name" value="${esc(key)}">`;
 if(a==="create")return show("新增本机账号",form(a,nameField+select("角色","role",roleOptions)+pass("临时密码（至少 12 个字符）"),"创建账号"));
 if(a==="reset")return show("重置密码 · "+key,form(a,hidden+pass("临时密码（至少 12 个字符）")+'<p>该账号所有会话将立即失效。</p>',"确认重置"));
 if(a==="access"){
  const u=accounts.find(x=>x.name===key);
  return show("账号权限 · "+key,form(a,hidden+select("角色","role",roleOptions,u.role)+select("状态","enabled",[[1,"启用"],[0,"停用"]],u.enabled),"保存权限"));
 }
 if(a==="ack")return show("记录预警处置",form(a,`<input type="hidden" name="alert" value="${esc(key)}"><p>${esc(report.alerts.find(x=>x.id===key).reason)}</p>${field("处理说明或跟进单号","note",'maxlength="300" required')}<small>此操作保留风险事实，不会关闭复核任务。</small>`,"确认已阅并记录"));
 if(a==="assign"){
  const list=accounts.filter(x=>x.role==="reviewer"&&x.enabled&&x.name!==batch.creator).map(x=>[x.name,x.name]);
  return show("分配两名独立复核员",list.length<2?'<p>请在账号权限中先创建或启用两名复核员。导入人不能复核自己的批次。</p>':
   form(a,select("复核员 A","first",list,review.team[0])+select("复核员 B","second",list,review.team[1]||list[1][0])+'<small>任一方首次提交后，人员分配即锁定。</small>',"保存分配"));
 }
 if(a==="task")return taskView(key);
}
async function run(fn){
 if(busy)return;busy=true;
 const current=document.activeElement;
 if(current?.tagName==="BUTTON")current.disabled=true;
 document.querySelectorAll(".error").forEach(e=>e.hidden=true);
 try{await fn()}catch(err){
  const box=modal.open?modal.querySelector(".error"):root.querySelector(".error");
  if(box){box.textContent=err.message;box.hidden=false;box.scrollIntoView({block:"nearest"})}
  else toast(err.message,true);
 }finally{if(current?.tagName==="BUTTON")current.disabled=false;busy=false}
}
document.addEventListener("click",e=>{const b=e.target.closest("[data-a]");if(b)run(()=>handle(b.dataset.a,b.dataset.key))});
document.addEventListener("submit",e=>{e.preventDefault();const f=e.target;run(()=>doForm(f.dataset.form,Object.fromEntries(new FormData(f))))});
document.addEventListener("change",e=>{
 const x=e.target, f=x.form;
 if(x.id==="pick")run(()=>go(screen,+x.value));
 if(x.name==="mode"){
  const book=x.value==="book";$("#book").hidden=!book;$("#separate").hidden=book;
  f.elements.workbook.required=book;for(const k of Object.keys(roleNames))f.elements[k].required=!book;
 }
 if(x.name==="template"){
  const t=templates.find(t=>t.id===+x.value);if(t){f.elements.profile.value=t.profile;f.elements.comma.checked=t.comma}
 }
 if(x.name==="profile")f.elements.template.value="new";
 if(x.name==="outcome"){
  const follow=x.value==="follow_up";$("#follow").hidden=!follow;
  f.elements.owner.required=f.elements.due.required=follow;
 }
});
run(async()=>{const s=await api("state");me=s.user;version=s.version;if(!me||me.change)login(s.setup);else await go("home")});
