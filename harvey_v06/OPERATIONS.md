# v0.6.0 试点运维与独立验收

以下命令在解压目录执行。本机启动见 README.md。所有正式配置、目录、数据库、日志、源表、凭据与交接包均存放在企业批准的受控环境。示例只含虚构值。不要将企业文件提交到公开仓库。

先阅读 [企业试点清单](PILOT.md)。本页的 `--preflight` 是账务与归档检查，`--pilot-review` 才会检查试点材料。两者均不会授权上线。

## 先对副本执行只读检查

v0.6.0 默认目录改为 `~/.harvey-biostat-v06`。启动旧库可能注销旧会话并写入审计事件。先停止旧版，保留原库、归档和原程序，对停机后的一致性副本操作。v0.4 及更早的数据库应在对应版本回放。以下路径为示例。

```sh
python3 -I Harvey-Review.pyz --data /srv/pilot-copy --archive /srv/checkpoint-copy --preflight
echo $?
```

| 退出码 | 结果 | 处理 |
| --- | --- | --- |
| 0 | `checks_clear` | 保存本次 JSON、审计事件数、末条摘要及归档覆盖数。交由业务与 IT 另行签批 |
| 1 | `hold` | 查看 `issues` 和 `checks[].blockers`。无有效批次、有待处理项、未配置独立归档、缺少首次回执或归档落后都会暂停 |
| 2 | 检查失败 | 核查路径、权限、数据库完整性和独立回执。曾记录归档回执的库必须提供对应的归档目录 |

该命令在只读事务内检查 SQLite、外键、审计链、批次摘要、复核分配、有效批次和归档。输出含金额、摘要及问题计数，作为内部材料保管。数据库与归档分属不同存储，活动期的查询、导出也会新增审计事件。建议在正常停止服务并完成最后归档后核查，避免并发变化。没有独立归档的本机试用可省略 `--archive`，此时返回 1。首次启动空白本机工作区可运行 `python3 -I Harvey-Review.pyz --no-demo --data ./trial-data --archive ./trial-archive`，须预先创建独立的归档目录。

旧库检查使用有效批次的明细内容摘要筛查跨年重复，标记 `year_collision`，不会自动删减汇总。内容已变化的重复记录可能漏检。请由财务核对原始编号、期间和单据后在新工作区重建正确的有效批次，保留原审计记录。新导入另按单据键核对不同年度，即使金额改变仍可命中。单据年度字段与批次不一致时，先在 ERP 端核对并拆分。个人本机接口为保留早期调用方式，省略年度时仍按截止年推定，正式验收必须显式给出年度。

已签认的批次仍可能有未配对任务、冲突、待跟进或已确认问题。没有建单的预警、未关闭的当前或前序版本工单也会阻止通过。检查只覆盖有效批次及其前序未结工单，内置演示批次不计入。手工导入的测试文件无法与实际业务自动区分，必须单独建库。`approval` 始终为空。单批证据可核对当时的复核、签认和当前工单，跨年及前序状态仍需回查完整数据库。核查结果不证明外部归档物理隔离、人员身份唯一性、数据源完整性或系统合规。

## 一　只读交付目录

```sh
python3 -I Harvey-Review.pyz --data local-drop-trial --drop examples/drop
```

首次设置管理员后，从「导入与映射」点击「预检交付目录」。检查两行订单、三行收货、两行发票，控制总额应为 EUR 610，确认写入。再预检时应提示重复。适配器由人触发，通过固定目录读取上游导出，未对接具体 ERP 租户的 API，也没有后台轮询或回写。

按 examples/drop/manifest.json 建立交付清单。三份文件的固定基础名依次为 orders、receipts、invoices，后缀选 csv、tsv 或 xlsx。每份文件仅使用一个格式，清单 files 中写明格式和原文件 SHA-256。可用 `shasum -a 256 orders.csv receipts.csv invoices.csv` 核对。control 取自独立 ERP 报表，使用十进制字符串。自定义列可在清单中增加 mapping，按表名填写标准字段到源列名的映射，参照已验证的 report.json。rules 可设置 target、minimum、rise，comma 控制文本小数点。

上游在独立暂存区准备文件，最后原子发布 manifest.json。目录只对服务账号授予读取权限。服务在预检与确认时分别读取、校验文件及工作区，拒绝链接、摘要不符、清单中途变更和前次预检摘要不匹配。若交付中断，在原目录重新完整交付后再试，整个批次成功才入库。对含同一组织不同来源的文件，应另建工作区。保留原始文件、交付清单和授权依据以便复算。

## 二　企业身份网关

本程序只监听回环地址，由同机受控反向代理提供唯一的 HTTPS 入口。企业身份网关负责 OIDC 登录、会话、MFA 策略、退出与签发短期断言。本程序校验网关签名并执行授权。未内置浏览器 OIDC 授权码流程、动态密钥发现、目录同步服务或证书部署。

1. 在隔离虚拟环境中从组织认可的软件源安装 requirements-enterprise.txt。实际测试环境版本记录在 TEST-RESULTS.txt。标准本机模式无需安装这些依赖。非 UTC 时区需系统具备相应时区数据。
2. 将 examples/gateway.example.json 和 examples/people.example.json 复制到服务账号只读的配置目录。替换示例域名、签发者、受众、法人、采购组织、源系统、时区、退出路径和目录路径。使用组织签发端提供的 RSA 公钥 PEM，按 kid 配置，一次可配置多把公钥用于轮换。轮换时先原子增加新 kid，验证两把公钥，再切换上游签发端，待旧断言过期后移除旧 kid。每次请求重读公钥及人员目录。旧 kid 退役后不再接受对应断言，读取失败时拒绝访问。验签公钥集变化在成功认证时写入审计摘要。签发者、受众、工作区、目录路径等变动需要另行变更控制。不要将签名私钥放在工作台或此包内。
3. 在 people 中为每位员工分配一个稳定的 person 和唯一 name。别名放入同一人的 subjects 数组。角色取 README.md 所列英文值，enabled 为布尔值。受控更新目录时使用原子替换。每次请求重读目录，禁用或移除身份后旧断言不能继续访问。人员、账号及历史 subject 不得转给他人。企业管理员负责核实自然人唯一性，软件无法识别错误登记成不同员工的同一人。
4. 网关必须删除客户端传入的 X-Harvey-Identity，自行注入唯一的已签名 JWT。算法 RS256，RSA 公钥至少 2048 位。校验 kid、iss、aud、sub、iat、exp、org、entity，aud 为单一字符串，时间以秒计，有效期最多 600 秒。网关保留浏览器发来的原始 Origin 和公开 Host，透传 X-Harvey、X-Actor。禁止代理替外部请求补造可信 Origin。X-Actor 仅用于校验会话是否变化。
5. 网关接管退出路径及未登录访问。签名缺失、目录无效、法人或组织不符时拒绝访问。企业模式没有演示批次、默认账号或本机密码回退。先用测试目录验证撤权、改派、跨组织拒绝和退出。对每一套工作区独立分配入口、服务实例、私有数据目录和归档目录。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-enterprise.txt
.venv/bin/python -I Harvey-Review.pyz --enterprise /srv/review-config/gateway.json \
  --data /srv/review-data --archive /mnt/review-vault --interval 300 \
  --drop /mnt/review-inbox --no-browser
```

目录路径是部署示例。先将服务文件与试点数据分开，确保数据库目录仅供服务账号访问。归档位置须独立、预先创建并支持临时文件、同步和硬链接。服务只能创建新回执，归档端另设保留和删除管理。企业网关、密钥轮换、数据备份与恢复需要企业 IT 验收。该程序是单进程、SQLite、串行写入的受控试点架构，未验证多节点和高可用。

## 三　归档与证据核验

默认每 300 秒校验事件链并记录独立摘要，可通过 --interval 设置最少 10 秒。审计页显示最近成功时间和错误，管理员可立即归档。失败后定期重试，新回执覆盖截至当时的全部事件和关键追加表的前缀摘要。旧回执保留，已经记录过归档的库若发现归档目录为空将告警。检测到归档失败、目录丢失、已归档记录不一致或超过两个周期再加十秒未成功检查时，暂停导入、签认、工单、复核、改派和供应商关联。保留读取、身份及账号管理、导出、审计和恢复功能。挂载恢复后，须由管理员立即归档成功或等待下一次自动归档成功。检查和持久写入之间仍有故障窗口，摘要按周期生成。归档保存摘要，不能代替数据库和原始文件备份。

审计事件含 UTC 时间、账号、角色、操作、对象、结果和必要摘要，覆盖鉴权、授权拒绝、读取、导入、关联、分配、评价、改派、裁决、签认、工单及导出。静态资源、本机状态探测和操作系统文件复制不属于业务事件。页面按浏览器时区显示事件。查询和导出的审计记录出现在后续快照中。独立保存完整审计 JSON、事件数、末条摘要和相关导出事件的 file_sha256。

```sh
python3 -I Harvey-Review.pyz --verify
python3 -I Harvey-Review.pyz --verify-file audit.json
python3 -I Harvey-Review.pyz --verify-bundle Harvey-B0001.zip
```

使用自定义数据库时为数据库命令传入相同 --data，已配置独立归档的库应在 --verify 和 --backup 时同时传入 --archive。校验日志时可加 `--pin "$HEAD_SHA"` 对照独立保存的末条摘要。校验交接包时可加 `--pin "$BATCH_SHA" --digest "$EXPORT_SHA"`，前者取自批次，后者取自独立留存的该次 export 审计事件详情。只检查包内清单可发现不一致，无法确认整包来源。可信基准必须在交接包之外。具有数据库和归档双重控制权的人员仍可能整体替换记录。

| 文件 | 核查内容 |
| --- | --- |
| batch.json、report.json | 批次摘要、来源摘要、字段映射、规则、口径、任务及来源行 |
| version.json、control.json、reconciliation.csv | 前后版本、修订理由、核对签认、控制金额、数量与排除金额 |
| history.json、review.json、decisions.csv | 改派、原意见与更正、工单、裁决、当前有效结论。未配对正文隐藏 |
| suppliers.csv、delivery.csv、matches.csv、trends.csv、costs.csv | 供应商、交期、三单及成本明细 |
| acknowledgements.json、audit-tip.json、SHA256SUMS | 已阅记录、导出前的事件位置、文件摘要 |

### 备份和恢复演练

采用独立归档时，先停止服务。v0.6.0 在源库先记录备份请求，再同步独立回执，校验事件位置一致后生成去会话的快照。成功时命令返回 `backup_created` 及 SHA-256，失败的请求事件仍可保留。该事件不能证明备份文件已交付。保留返回值中的摘要，并按 [验收流程](PILOT.md) 运行 `--restore-drill`。数据库备份仍含敏感采购与身份信息，应按企业要求加密保管。恢复命令不会自动回滚业务数据或替换运行库。

先创建私有备份目录。备份命令要求新的目标文件名，保存 SQLite 一致性快照并清除备份中的会话。备份先在目标目录下的私有临时目录完成核验，再用硬链接生成目标文件。目标文件系统须支持硬链接，已有文件不覆盖。下面是独立本机试用演练，已使用归档时必须额外核验受控回执。

```sh
mkdir -m 700 backup-v06
python3 -I Harvey-Review.pyz --backup backup-v06/review.sqlite3
mkdir -m 700 restore-v06
cp backup-v06/review.sqlite3 restore-v06/review.sqlite3
python3 -I Harvey-Review.pyz --data restore-v06 --verify
python3 -I Harvey-Review.pyz --data restore-v06 --port 8876
```

真实恢复前停机，保留原库和原归档，在新目录验证恢复副本。若独立回执比恢复库更新，应暂停恢复上线，查找覆盖回执的快照并核查数据缺口，不能通过清空回执或省略归档参数强行上线。恢复演练记录起止时间、事件数、关键批次摘要、对账结果、人员状态、工单和待处理缺口。企业库必须保留企业身份配置和独立归档。

## 四　独立人工盲评

将未参与调参的获授权样本单独导入并导出证据包。验收负责人先书面确定类别、范围、精确率与召回率门槛。以下百分比只是演练参数。预登记会对批次全部三单组和有归属的供应商生成评估行，覆盖有、无预警两类样本。

```sh
python3 -I Harvey-Review.pyz --register Harvey-B0001.zip --precision 90 --recall 80 --out holdout
```

独立保管命令打印的登记摘要和 sealed.json。只向盲评人员提供 blind.csv 及受控原始单据，不能提前提供模型结果、报告、密钥文件或复核意见。工具使用来源行定位，supplier 以首笔订单行引用供应商。保留 UTF-8 编码、表头、样本编号和来源列。expert 填 yes、no、unknown 或留空。unknown 必填 unknown_reason。manual_seconds 和 tool_seconds 可成对填写正整数秒，分别为人工和工具流程用时。

```sh
python3 -I Harvey-Review.pyz --score holdout/sealed.json --pin "$REGISTRATION_SHA" \
  --labels holdout/blind.csv --out results.json
```

将 REGISTRATION_SHA 设为之前独立保留的登记摘要。修改阈值、来源行、重复样本或摘要不符会中止。结果含重复发票、币种不符、迟到、逾期、交期不足、价格异常以及四类供应商提示的 TP、FP、FN、TN、缺失、无法判断、用时中位数和第 90 百分位。精确率为 TP / (TP + FP)，召回率为 TP / (TP + FN)。无分母显示 null。缺少独立负样本核查、存在未判或未标注时不报告该类召回率。退货和冲销单列为未覆盖，须人工检查。threshold_met 只说明对应样本与事先登记门槛的比较，approval 保持空值，不能触发上线或付款。
