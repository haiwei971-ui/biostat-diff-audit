# 第八轮 Pharmaverse 独立盲测

**仅供协调人和维护者阅读。** 评审应只收到各自的离线包。人工终稿待收，精确率、召回率、漏报率与误报率均留空。

## 先锁规则和样本，再看结果

1. [预登记](https://github.com/haiwei971-ui/biostat-diff-audit/commit/35127230915ee4528888af64b984d3674c46e6cb) 固定了 [1c2c360](https://github.com/haiwei971-ui/biostat-diff-audit/tree/1c2c3607e33ab76dda0c5dd9f1f6ed0b0097df63) 的 `experimental-4` 规则、`cdisc` 预设与历史评测基线。[摘要清单](../evaluation/pharma8/freeze.json) 覆盖 88 个文件。核验失败即停止，不涉及分支权限变更。
2. [抽样方案](../evaluation/pharma8/README.md) 使用截至 2026-06-30 UTC 的默认分支历史。按预定顺序，从未进入既往 1,980 份补丁索引的项目中选择 5 个，每个项目抽 6 份实现代码和 4 份测试代码。按项目、提交、补丁及正文去重，核对两端 Git 对象。`admiralmetabolic` 仅有 5 份可用实现补丁，未达到 6 份的要求，按计划顺延。
3. [预测前登记的样本与分配摘要](https://github.com/haiwei971-ui/biostat-diff-audit/commit/e07075d73b805af0d2d84a256b1bed1f4ab6e67b) 覆盖 50 个提交、33 个不同的源文件，来自 admiralpeds、admiralvaccine、datacutr、sdtmchecks 和 cardinal。详见[抽样记录](../evaluation/pharma8/selection.json)。每个提交只选一个文件。目的性抽样限制了对其他项目的推断。
4. [首轮汇总](../evaluation/pharma8/results.json) 保留全部 50 份。样本映射、逐条预测、原始补丁及选票分别私存。本轮未根据表现更改规则、补选或剔除样本。若据此调优，请将本轮转为回归集，并另取未见样本验证。

## 如何解读这次结果

| 同一批 50 份补丁 | 结果 | 说明 |
| --- | ---: | --- |
| 原始短补丁完整解析 | 45/50 | 106/111 个差异块，整文件为 50/50 |
| 短补丁与整文件的有序观察列表相同 | 41/50 | 包含 36 份两边都为空 |
| 至少一边有观察记录时列表相同 | 5/14 | 8 份仅短补丁有记录，1 份两边都有且内容不同 |
| 列表相同且两边都没有待核调用方 | 30/50 | 15 份短补丁共留下 20 项调用方待办 |
| Git 函数上下文与整文件的观察和调用方均一致 | 43/50 → 47/50 | 补看本地上下文后解决了 4 项调用方待办 |

两种输入各有 2 份进入 `review`。观察列表还包括请求补上下文的记录、位置和指纹。9 份列表差异中有 4 份已完整解析，单靠提高解析覆盖率无法消除这些差异。两种输入共用扫描器，不能据此判定哪边正确。

Git 复验用已核对的单文件前后版本在临时仓库中重建提交对。50 对均通过证据核验，主扫描解析 61/64 个差异块，复验后仍有 3 份列表不同。共有 13 份需要人工关注，各项原因可能重叠。没有执行上游项目代码或整套项目测试。该比较与原始短补丁比较共享样本，不能合并计算。

## 人工评审与评分

新批次与此前 1,000 份评审完全分开。先核实并分别记录评审的资质、独立性和是否见过结果。A、B 各自按独立顺序完成 50 份原始短补丁，每份对 15 条 R 规则标注 `review`、`quiet` 或 `context`，并记录理由和用时。页面隐藏路径与预测，但代码本身可能透露来源。

只收取两份原始 `Harvey-P8-*-final.json`，放入解压后的协调目录。在该目录运行 `python3 -I -B coordinate.py status`。若有分歧，使用 `disputes` 生成 C 的任务清单。C 看不到前两人的选票，只有争议规则采用 C 的判断。按协调包说明核实独立性并锁定选票，另存锁定摘要后再接触预测。摘要用于核验完整性，封存 ZIP 未加密。请限制访问并保留只读原件。

[评分工具](../evaluation/pharma8/coordinate.py) 以补丁是否需复核为主要终点。任一规则判为复核即为阳性。没有阳性但仍需上下文的样本单列，不作阴性。扫描器仅有上下文请求时按未触发复核处理。分别报告两种输入的初始评审一致性、纳入数与排除数、混淆矩阵及逐规则结果。分母为零时保留 `null`。模拟数据仅用于软件测试。

## 真实 R 与复现

[实际运行](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52247242812/job/161570033096) 使用 R 4.3.3、testthat 3.2.1、dplyr 1.1.4、survival 3.5.8。[23 对合成用例](../evaluation/pharma8/runtime-results.json) 的运行效果、严格解析、目标规则判断均符合预期，其中 17 对预期触发、6 对预期安静。例如 `sum(z, TRUE)` 可以改变数值，却没有打开 `na.rm`。这些受控对照无法替代对项目变更的人工定性。

首次封存后，主分支的 [05231cf](https://github.com/haiwei971-ui/biostat-diff-audit/commit/05231cffffc7541ae4e0d28115904abf1aa1e821) 修改了非代码文件的覆盖报告。该版本不属于本轮基线。CI 在主分支运行日常回归，另取固定提交比对封存材料、核验 88 个文件并执行本轮 R 对照。不要在变动过的主分支上重写摘要。

在包含下列提交的本地仓库中，用一个全新工作目录复现。运行 runtime 需要上述 R 环境，运行 replay 需要预测保管人解压私有封存包，并将路径替换为实际目录。精确复现会比较完整汇总（含 Git 2.56.1 版本字符串）及逐字节预测。

```bash
git worktree add --detach ../p8-repro c41c7496ef6986950bd3db3894ffe91356b14371
cd ../p8-repro
python3 -B -m evaluation.pharma8.guard
python3 -B -m evaluation.pharma8.runtime
python3 -B -m evaluation.pharma8.replay /private/sealed /private/sealed/cache --check
```
