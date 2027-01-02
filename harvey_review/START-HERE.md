# Harvey BioStat Review v0.3 试用指南

适用于药企生统代码复核和医疗器械采购对账。本版在本地运行，先用虚构数据或经授权的脱敏导出表试用。请把原表、金额、复核记录及摘要留在受控目录，切勿放入公开代码仓库。

## 先看管理层报告

解压全部文件，先打开 `demo/management.html`，点右上角“中文”。可打印或存为 PDF。再打开 `demo/index.html` 查看逐项任务。只看示例无需安装 Python。仓库源码用户可运行 `python3 -B -m harvey_review --pilot --out ../demo` 生成同一组合成数据。

- 交期以 2026 年 12 月 31 日为截止日。12 行订单中，7 行按时收齐，2 行迟到收齐，1 行到期未收齐。1 行未到期，1 行收货日期缺失。已评分 10 行，及时率 70%。
- 供应商 S0001 的 5 行订单有 2 行迟到。搜索 G00011，能看到分两次收货的订单因最后一批到晚而延误。S0003 只有 1 个可评分订单行，不能依据小样本直接淘汰供应商。
- 同一供应商、物料、单位和币种下，按发票月份计算数量加权单价。上月缺失或均价为零时不估算环比。S0001 的对应物料从 11 美元降至 9 美元，当月采购 120 件，按上月均价推算少支出 240 美元。
- 按外部基准单价计算，美元组净少支出 255 美元，欧元组净多支出 290 欧元。基准差额、环比影响和订单价差为不同口径，不能累加，也不能直接当作已实现的财务节约。

完整数据请查看 `suppliers.csv`、`delivery.csv`、`trends.csv`、`costs.csv` 和 `matches.csv`。供应商和物料代号只在本次运行内有效。通过原表行号回查身份，切勿用代号跨批关联。

## 导入自己的原表

在已解压的目录打开终端，使用 Python 3.10 或以上版本。带 Tk 的桌面环境可运行下方命令，按窗口提示选择一个工作簿或三个独立文件。输出位置请选本地私有目录。

```bash
python3 -I harvey-biostat-review.pyz --pick
```

也可以使用以下任一命令。带日期的原表须指定截止日。把示例路径换成自己的文件路径，每次使用全新输出目录。仅使用 GitHub 源码做采购对账时，将命令开头的 `python3 -I harvey-biostat-review.pyz` 换成 `python3 -B -m harvey_review`。

```bash
python3 -I harvey-biostat-review.pyz --workbook private.xlsx --as-of 2026-12-31 --out qc-01
python3 -I harvey-biostat-review.pyz --erp sap --as-of 2025-12-31 --orders examples/sap/orders.csv --receipts examples/sap/receipts.csv --invoices examples/sap/invoices.csv --out qc-sap
python3 -I harvey-biostat-review.pyz --erp oracle --as-of 2025-12-31 --orders examples/oracle/orders.csv --receipts examples/oracle/receipts.csv --invoices examples/oracle/invoices.csv --out qc-oracle
python3 -I harvey-biostat-review.pyz --orders orders.csv --receipts receipts.csv --invoices invoices.csv --out qc-02
```

工作簿请使用 `.xlsx`，三张表分别命名为“采购订单”“收货”“发票”或 Orders、Receipts、Invoices。三个独立文件可以混用 XLSX、CSV 和 TSV。CSV 请使用 UTF-8。若所有文本表均用小数逗号，使用分号或制表符分列并加 `--decimal-comma`。不支持千位分隔符。

| 原表 | 三张表均需的字段 | 该表额外字段 |
| --- | --- | --- |
| 采购订单 | 采购单号、订单行号、供应商编码、物料编码 | 采购数量、采购单价、币种、单位 |
| 收货 | 采购单号、订单行号、供应商编码、物料编码 | 收货单号、收货行号、收货数量、单位 |
| 发票 | 采购单号、订单行号、供应商编码、物料编码 | 发票号、发票行号、开票数量、发票单价、币种、单位 |

带日期的标准样例为 `pilot-orders.csv`、`pilot-receipts.csv` 和 `pilot-invoices.csv`。采购订单可增加“承诺交期”和“基准单价”，收货表可增加“收货日期”，发票表可增加“发票日期”。日期支持 YYYY-MM-DD、YYYYMMDD、DD.MM.YYYY 和 Excel 整数日期。先筛除截止日之后的收货和发票。无可用日期时不推测交货及时率。

SAP、Oracle 模式读取已整理好的明细导出表，字段见 `OPERATIONS.md` 及 `examples` 子目录。每一行需要能关联供应商、物料和唯一的采购订单行。SAP 的 NETPR 必须配套 PEINH。过账日期或交易日期只可用作近似交货日期，考核时须回查真实到货凭据。请在导出前处理冲销、退货、跨主体记录及多个交付计划。工具不会登录 ERP。

建议复制随附的三个 CSV 样例并保留表头，替换全部样例明细。首个非空行须为表头。Excel 请先另存为纯值副本，移除公式、合并单元格、小计和总计。隐藏和筛选掉的行仍会被读取。编号、行号应存为文本，尤其要保留前导零。只修改 Excel 显示格式无法恢复丢失的零。

每批限定一个采购主体和相同截止口径，先统一税费、计价单位和包装规格。按采购单号与行号归组，忽略首尾空格与大小写，逐项核对供应商、物料、单位和币种。收货和发票分别汇总。缺少订单引用的明细单独送审。未完成收货、分期开票未齐等情况先核对截止日期。系统不猜测缺失关联，不自动换算包装，不处理负数退货或贷项通知单。

## 人工复核与交接

1. 另行保存终端输出的 `review_sha256`。在工作台根据 PO、GR、INV 显示的原表行号回查订单、收货和发票。`matches.csv` 含所有组，`review.json` 含可比发票逐行差额。
2. 每份记录使用一位复核人的代号。先填理由和证据编号。选择“待跟进”时还要填跟进人代号和日期。已核实的项目选择“确认问题”或“排除问题”。
3. 点击“导出记录”，把 JSON 保存到原始报告目录之外。关闭前确认文件确已保存。下次可用“导入记录”继续，建议保留每版快照。
4. 交接前使用同一版本、原文件和原参数复验。以下命令对应上面的工作簿示例。把摘要和记录名换成实际值。原表有变化时新建一批，不要覆盖原报告。

```bash
python3 -I harvey-biostat-review.pyz --workbook private.xlsx --as-of 2026-12-31 --check qc-01 --review-sha256 "替换为独立保存的摘要" --answers notes.json
```

## 双人复核示例

两位复核人分别从同一批次的空白清单开始，各自导出一份 JSON。不要在另一人的记录上换名。两份记录都与原始报告摘要绑定。试用包中的 `reviewer-a.json` 和 `reviewer-b.json` 是模拟意见，打开 `paired/management.html` 看比对结果，`paired/decisions.csv` 可回查具体冲突。

复现内置演示时，在 `demo-run.json` 中找到 `review_sha256` 对应的 64 位摘要，替换示例文字。真实业务请使用独立保管的摘要，并将 `--pilot` 换成原来的三个输入、格式和日期参数。

```bash
python3 -I harvey-biostat-review.pyz --pilot --check demo --review-sha256 "替换为摘要" --answers reviewer-a.json --second-answers reviewer-b.json --handoff qc-paired
```

意见相反、仍待跟进及未完成的任务计入待处理。双方都确认有问题时，仍须由业务负责人采取纠正措施。工具只比对代号和记录，不认证真实身份。新生成的交接目录须放在原报告目录之外。v0.2 记录仍应使用原版本复验。

出现 `verified` 表示复验通过。`outstanding` 在单人模式下为待复核和待跟进之和。退出码 0 表示未生成任务，1 表示成功生成了需人工处理的任务，记录齐全后复验仍保留 1。退出码 2 表示停止，须检查输入和提示。工具不核实人员身份或证据真实性，不能代替审批、电子签名和付款授权。

每个文件最大 8 MB，每张表最多 1 万行数据，最多 256 列，每次合计 2,000 项任务。超限时按完整单据范围分批，跨批另查重复项。若不能保证同一单据留在同一批，应先在源系统整理。

如需同时复核生统和测试代码，运行 `python3 -I harvey-biostat-review.pyz --demo --out qc-code` 查看 11 项合成任务。具体构建和 Git 用法见英文 README。
