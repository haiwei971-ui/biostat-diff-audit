/* Render unit tests with in-memory data. No browser or network access. */
const fs=require("node:fs"), vm=require("node:vm"),assert=require("node:assert/strict");
const fixture=JSON.parse(fs.readFileSync(0,"utf8"));
const nodes={};
function fake(){
 return {open:false,innerHTML:"",close(){this.open=false},showModal(){this.open=true}};
}
const sandbox={document:{
 querySelector(sel){return nodes[sel]??=fake()},querySelectorAll(){return []},addEventListener(){}},
 location:{hash:""},URLSearchParams,assert,fixture,console};
const script=fs.readFileSync(__dirname+"/../harvey_console/static/app.js","utf8");
const render=script.slice(0,script.lastIndexOf("run(async()=>{const s=await api"));
vm.runInNewContext(render,sandbox);
function check(script){vm.runInNewContext(script,sandbox)}
check(`version=fixture.version;login(true);assert.match(root.innerHTML,/创建本机管理员/);
 login(false);assert.match(root.innerHTML,/登录工作台/);
 me=fixture.me;batches=fixture.batches;batch=batches[0];
 ({report,actions,review,tickets:cases,versioning:registry}=fixture.data);
 workspace=fixture.state;pilotData=fixture.pilot;portfolioData=fixture.portfolio;caseList=portfolioData.cases;
 logs=fixture.logs;accounts=[me];templates=[];
 assert.equal(pilotData.controls.length,7);
 assert.equal(pilotData.approval,null);
 assert.equal(fmt("1250.123456"),"1,250.123456");
 assert.equal(pct("70.00"),"70%");
`);
for(const [key,term] of Object.entries({pilot:"企业验收清单",home:"70%",overview:"跨批次交付表现",reconciliation:"财务核对",review:"T0001",risk:"S0003",users:"管理员",audit:"日志",upload:"导入方式"})){
 check(`screen="${key}";render();assert.ok(root.innerHTML.includes("${term}"));assert.doesNotMatch(root.innerHTML,/undefined|NaN|object Object/);`);
}
check(`screen="upload";draft={headers:fixture.headers}; render();assert.match(root.innerHTML,/供应商编码/);
 draft.headers.orders.labels.push('<img src="test">'); render();assert.ok(!root.innerHTML.includes('<img'));
 draft.checked=fixture.check;draft.pending=fixture.pending;render();assert.match(root.innerHTML,/确认写入本机/);
 draft.checked.plan.kind="duplicate";render();assert.doesNotMatch(root.innerHTML,/确认写入本机/);
 draft.checked.plan={kind:"year_conflict",year:"2026",conflicts:[{batch:2,year:"2025",matched:7}]};
 render();assert.match(root.innerHTML,/跨年度单据重叠/);assert.doesNotMatch(root.innerHTML,/确认写入本机/);
 draft.checked.plan.kind="revision";render();assert.match(root.innerHTML,/修订依据/);
 contacts=["admin"];ticketView(report.alerts[0].id);assert.match(modal.innerHTML,/保存工单/);
 workspace.enterprise=true;screen="users";render();assert.match(root.innerHTML,/企业人员目录/);assert.doesNotMatch(root.innerHTML,/临时密码|重置密码|改密/);
 workspace.enterprise=false;
 screen="overview";render();assert.match(root.innerHTML,/分币种核查进度/);
 workspace.archive={error:"paused"};screen="reconciliation";render();assert.match(root.innerHTML,/暂停业务写入/);
 assert.match(root.innerHTML,/双人复核未完成/);workspace.archive=null;
 me={role:"reviewer",name:"one"};screen="review";render();
 assert.ok(!root.innerHTML.includes('导出证据包'));assert.ok(!root.innerHTML.includes("账号权限"));assert.ok(!root.innerHTML.includes("试点验收"));
 taskView("T0001");assert.match(modal.innerHTML,/判断依据/);assert.match(modal.innerHTML,/证据索引/);
 const entry=review.items.T0001;
 entry.votes={one:{version:1,at:"2026-10-02",reason:"a",reference:"b",outcome:"confirmed"}};
 taskView("T0001");assert.match(modal.innerHTML,/撤回未配对/);assert.match(modal.innerHTML,/追加意见/);
 me={role:"arbiter",name:"judge"};entry.status="conflict";entry.paired=true;entry.stamp="a";
 render();assert.doesNotMatch(root.innerHTML,/导出证据包/);
 taskView("T0001");assert.match(modal.innerHTML,/独立裁决/);
 me={role:"auditor",name:"aud"};taskView("T0001");assert.ok(!modal.innerHTML.includes("确认并提交"));
 report.tasks=[];report.alerts=[];report.analytics.suppliers=[];report.analytics.costs=[];
 for(const key of ["home","review","risk"]){screen=key;render();assert.ok(!root.innerHTML.includes("undefined"))}
 `);
console.log("UI templates OK: setup/login, 9 sections, mapping, preview, role views, escaped headers, empty views");
