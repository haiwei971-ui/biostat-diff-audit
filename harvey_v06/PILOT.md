# Harvey BioStat Review v0.6.0 · 企业试点验收

**当前范围**　单一法人、单一采购组织、单一来源，选择一个已关账期间。以脱敏正向采购为限。试点不连接生产 ERP、不回写数据、不放款、不执行电子签名。使用合成数据跑通流程后，应另建企业试点工作区。切勿提交企业导出、人员目录、数据库或证据包到 GitHub。

**Pilot scope**　Use a closed accounting period from one authorized entity, purchasing organization and ERP. Keep training data separate. This is a procurement review tool. An evidence check never signs an electronic record, certifies a regulated system, releases a product or authorizes payment.

## 1　受控试点之前

1. 采购、财务、QA 与 IT 在公司变更单上确定用途、授权范围、数据保留期、试点人员和退出条件。提前冻结差额容忍规则、覆盖范围、盲评阈值、响应时间目标、运行时长及恢复目标。保留原有业务流程和回退方式。
2. 配置原子更新的 SSO 人员目录、独立归档、单独的试点数据目录。具体命令见 [OPERATIONS.md](OPERATIONS.md)。保持原 v0.5.1 工作区只读，验证旧库副本后从获授权原表导入 v0.6 独立工作区。
3. 每个实际使用的 ERP 各做独立验收。SAP 重点核实单据年度、数量基准、计价单位、行金额及过账日。Oracle 重点核实供应商、订单行、发票行、收货交易类型和日期。对字典中没有明确业务含义的字段拒绝猜测。
4. 在后台「试点验收」查看有效批次、待处理批次、示例命中、归档覆盖，以及下列七类证据。访问本身会产生审计事件，在线页面仅供巡检。该页只对管理员和审计员开放。

## 2　七项验收记录

每项至少保存原始测试记录索引、预期结果、实际结果、差异处置及复核依据。材料存放在企业受控环境。样例列出建议范围，具体标准应在试点前由企业确定。

| 编号 | 责任方 | 实操与交付证据 |
| --- | --- | --- |
| ERP | 采购、财务 | 将获授权的三张表与 ERP 原始控制报表按法人、组织、单据年度、币种、单位核对。分别验证拆单收货、缺发票、跨期、重复入账、差额抵消和重算。核对行数、来源键、金额及排除原因，保留未解释差异清单 |
| KPI | 采购绩效 | 由第二人抽查冻结承诺日、收齐日、未到期、未知日期和抽样分母。核对供应商合并与改码、同物料同单位月均价、基准价差与财务认可节约额。不能跨币种或重复累计两种价格影响 |
| REV | 复核负责人 | 使用未调参数据预登记盲评阈值与选择规则，含阴性对照。记录误报、漏报与未知项。验证两名复核员独立提交、人员变更、冲突裁决、预警建单、关闭与重开 |
| IAM | 身份与安全 | 实际 HTTPS 网关、MFA 和企业账号登录。核验自然人唯一性、别名、跨法人拒绝、离职撤权、角色变更、网关退出和公钥轮换。确认无客户端身份头透传、无内部端口外露 |
| WEB | 业务用户 | 按企业支持清单在真实 Mac、Windows 和移动设备上记录浏览器版本及复核表现。实测模板变化、键盘操作、多标签页切换账号、超时、导出与手机横竖屏 |
| OPS | IT 运维 | 以预定业务峰值、真实异常比例和服务时长测试。核实并发写入、断开归档、恢复补传、停机备份、恢复登录、旧副本拒绝、回退及响应时间。保留实际 RTO、RPO 与服务告警记录 |
| QA | 质量与合规 | 由 QA 确定业务记录是否进入受监管范围，确认培训、偏差、变更、审计复查、留存与法律保全流程。对未覆盖事项指定责任人和处置日期 |

## 3　冻结快照并实际演练

下面的路径为示例。先停止试点服务并确认最后归档。数据库、独立归档、备份及验收材料分别存放。确认备份目标父目录存在且为私有目录。备份文件名和验收目录名必须是新的。

```sh
python3 -I Harvey-Review.pyz --data /srv/trial --archive /mnt/audit --preflight
python3 -I Harvey-Review.pyz --data /srv/trial --archive /mnt/audit --backup /mnt/backup/trial.db
python3 -I Harvey-Review.pyz --data /srv/trial --archive /mnt/audit --enterprise /etc/trial/gateway.json --pilot-init /srv/uat-01
python3 -I Harvey-Review.pyz --restore-drill /mnt/backup/trial.db --archive /mnt/audit --digest "$BACKUP_SHA" --out /srv/uat-01/drill.json
```

- 预检退出码 1 时先查看缺口，阅后可继续演练。退出码 2 表示校验或执行失败，应先排查。备份请求会新增事件并刷新回执，必须先备份再冻结验收目录。备份返回的 `sha256` 交另一保管人独立登记，复核后作为 `BACKUP_SHA` 使用。仅有申请事件不能证明文件已成功生成。
- 恢复演练只在私有临时目录执行，验证副本字节、SQLite 完整性、外键、审计链、业务摘要、归档回执和零活动会话。不会替换运行库或启动服务。实际故障恢复仍须在隔离主机验证网关登录、授权、数据可读性和业务连续性。
- 冻结后不要在源库操作。新事件、目录或密钥更新可能使原验收材料过期。出现新回执领先于备份时，应重新取得覆盖它的备份。不要删除回执。需要重做时保留原记录，并新建验收目录。

## 4　填写与核对

`--pilot-init` 生成 `assessment.json`、`checklist.txt` 和 `evidence/`。保留 schema、snapshot 和全部七个编号。每项填写 status、owner、reviewer、ticket、completed_at。status 只允许 pending、blocked、fail 或 pass。未完成的项目保留实际状态。通过项需两名不同的已启用账号，其中复核账号为管理员或审计员。ticket 使用 3 至 96 位字母、数字、点、短横、斜杠或下划线，以字母或数字开头。completed_at 使用 UTC 时间，如 `2027-01-02T08:15:00Z`。每个通过项必须提供独立的 UTF-8 证据索引文件，例如 `evidence/ERP.txt`，每份不超过 1 MB。引用受控证据及签认编号，不要复制密钥或个人信息。记录实际结论和例外，不能仅凭文件存在认定内容真实。

```sh
python3 -I Harvey-Review.pyz --data /srv/trial --archive /mnt/audit --enterprise /etc/trial/gateway.json --pilot-review /srv/uat-01 --out /srv/uat-first.html
python3 -I Harvey-Review.pyz --data /srv/trial --archive /mnt/audit --enterprise /etc/trial/gateway.json --pilot-review /srv/uat-01 --pin "$DOSSIER_SHA" --out /srv/uat-checked.html
```

首次计算返回 `dossier_sha256`，未指定独立摘要时预期退出码 1。由另一保管人对照工单与原件复核验收表、证据索引和恢复凭据，在独立受控存储中登记该摘要。第二次以登记值作为 `DOSSIER_SHA`。核实来源与真实性依赖外部核准及保管职责分离。摘要核验不能验证人工陈述、操作者真实身份或证据系统中的原件。

| 退出码 | 含义 | 后续处理 |
| --- | --- | --- |
| 0 | ready_for_review | 材料检查齐备，交采购、财务、QA 与 IT 评审，仍无上线授权 |
| 1 | hold | 存在数据、身份、归档、证据或外部摘要缺口。查看 issues 与 results |
| 2 | 执行失败 | 例如目录不可用、文件格式有误、独立摘要不一致或输出路径已存在。不得当作通过 |

本机身份、示例网关、缺少职责角色、已识别的样例输入、老版本批次、未结项目、回执不一致都会阻止材料齐备。原样示例按文件字节识别。另存的工作簿或变更后的文件可能无法识别，须核对授权和来源，禁止试用与企业材料混用。此处的角色校验使用冻结库、指定网关配置及人员目录快照，无法代替在线 IdP 验收。所有输出的 approval 均为空。

## 5　欧美质量体系适用性复核

本表是企业 QA 的讨论提纲。先区分普通采购分析、受监管的质量记录及原系统保留的法定记录，按实际产品、法域和预期用途决定验证范围。药品和医疗器械项目应各自评估。未验证本程序作为合规电子记录系统或电子签名系统的适用性。

| 参考材料 | 试点应向 QA 提交的证据 | 仍需外部确认 |
| --- | --- | --- |
| [FDA Part 11 适用范围与应用指南](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/part-11-electronic-records-electronic-signatures-scope-and-application) | 记录清单、目的、适用基础法规、保留系统、人工决定位置及数据流 | 适用性、电子签名、验证策略和留存责任 |
| [21 CFR 11.10](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-A/part-11/subpart-B/section-11.10) | 受限访问、审计复查、记录副本、导出验证、培训与变更记录 | 独立保管、长期可读性、人员资格与程序有效性 |
| [欧盟 EudraLex 卷 4 附录 11](https://health.ec.europa.eu/medicinal-products/eudralex/eudralex-volume-4_en) | 风险评估、数据传输核对、权限审查、备份恢复、业务连续性及变更管理 | 适用 GMP 范围、企业验证、供应商管理和周期性评审 |

暂停或回退时由负责人记录原因、受影响批次和未结事项。停止写入，独立保存新旧记录与对应摘要，按企业批准的流程回到原采购和复核系统，逐项核查期间新增记录。
