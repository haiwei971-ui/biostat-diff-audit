# Harvey 生统代码审查实验

当前覆盖 R 和 Python 的 19 种代码变更。工具读取统一差异文件，生成需人工复核的问题。它不读取分析数据，不对代码作者和动机作判断。此项目处于实验阶段，不能替代验证、统计复核、受控审计追踪或发布审批。

## 生存分析与 QC 复核

```bash
python3 -B -m biostat_audit examples/survival.diff --format markdown
```

示例通过三行 R 代码展示事件编码、时间变量和模型分层项同时改变的情况。预期输出三项复核提示。工具不会根据 CNSR 的数值自行认定事件或删失，应以项目规范和独立计数复核为准。

Markdown 清单按发现逐项列出未勾选的检查项、证据引用、复核人、日期和处置记录。GitHub Action 将清单写入任务摘要，同时在运行器生成同源 JSON 报告。检查运行成功时仍可能有待复核项。报告不会自动批准变更或发布版本。

[示例报告](../examples/survival-qc.md) · [规则边界](survival.md) · [GitHub Action 配置](github-action.md)

## 先跑合成样例

在可信的仓库目录中使用 Python 3.10 或更高版本。

```bash
python3 -B -m biostat_audit examples/missing.diff
python3 -B -m biostat_audit examples/missing.diff --format json
python3 -B -m unittest discover -v
```

样例增加了按 score 列删除缺失行的调用。对 2、缺失、6 三个合成值，非缺失均值仍为 4，行数由 3 变成 2。应出现一项 BSA-06，指向补丁中第一个文件的新文件第 2 行。复核时请检查受影响的分组、行数和唯一对象数，确认下游分母的定义。

## 从输入快照追到分母

```bash
python3 -B -m biostat_audit examples/statistical.diff --preset cdisc
python3 -B -m biostat_audit --repo /path/to/analysis --base HEAD~1 --preset cdisc --format json
```

第一条命令无需真实数据。示例预期在第 1、3、4、5 行依次给出 BSA-09、BSA-11、BSA-13、BSA-12，分别对应输入快照、筛选、合并和计数单位。第二条命令适用于可信的本地 Git 仓库，使用 `git diff -W` 比较已经提交的版本。默认目标为 HEAD，也可用 `--head` 指定。不纳入未提交改动。Git 能否识别完整函数取决于文件类型和配置。

如果差异块截断了正在修改的调用，可以针对同一对提交执行整文件复核。

```bash
python3 -B -m biostat_audit --repo /path/to/analysis --base HEAD~1 --head HEAD --whole-file --preset cdisc
```

`--whole-file` 只适用于本地 Git 比较。它强制严格解析，保持 2,000,000 字节和 50,000 行的输入上限，超限返回退出码 2。[GitHub Action](github-action.md) 使用 `whole-file: 'true'`。对照两次报告时，请先核对提交 ID，再比较规则和行号。上下文不同，补丁摘要也会不同。

- R 支持单步与多步 `|>` / `%>%` 管道回溯、六类 dplyr 连接、显式相等键、`n_distinct()`、`n()`、`distinct(...) |> nrow()`、`length(unique(...))` 以及指定分母变量上的 `nrow()` / `length()`。复杂的动态选择、`rlang` `!!` 注入和跨步骤数据流会转为 `needs_context` 提示人工核对。
- `--preset cdisc` 增加对 R 的 SAS、XPT、Parquet 读取调用以及 pandas 和 pyreadstat 部分读取调用的检查；默认规则同时对称检查 R（`read.csv`、`readRDS`、`readr::read_csv`、`write_xpt`、`write_parquet` 等）与 Python（`read_csv`、`to_csv`、`to_parquet`）对受保护目录的读写。预设的目录、数据帧、分析列和分母变量名见[配置表](statistical-review.md)，可用对应选项覆盖。
- 本地 Git 模式遇到二进制图片、纯权限变更、纯重命名或带空格/中文转义路径的 `diff --git` 条目时会记为 `coverage`（`needs_context`）继续完成审计，而不会直接报错中断。需要本地终端核对文件序号时可加 `--local-index`（仅输出至 `stderr`，不写入标准输出报告）。
- 预设只检查源码中的输入引用和规则线索，不验证文件内容、CDISC 标准符合性或 GxP 合规性。

## 复核重点

| 编号 | 触发条件 | 复核证据 |
| --- | --- | --- |
| BSA-01 | 新增无条件跳过测试 | 预期与实际运行的测试清单 |
| BSA-02 | 新增或改变环境跳过条件 | 运行平台和替代检查 |
| BSA-03 | R testthat 显式容差增大 | 版本、edition、量纲和边界值 |
| BSA-04 | NumPy 显式绝对或相对容差放宽 | 近零与大数值下的误差标准 |
| BSA-05 | R 均值计算排除缺失值 | 统计分析计划与非缺失数 |
| BSA-06 | pandas 新增或扩大按行删除 | 受影响的分母和排除原因 |
| BSA-07 | R 固定种子变更、删除或生成器设置改变 | 随机源、种子与重复运行证据 |
| BSA-08 | NumPy 固定种子丢失、改变或生成器切换 | 运行环境与重复计算差异 |
| BSA-09 | 受保护文件或预设数据集引用变化 | 经批准的输入清单和版本 |
| BSA-10 | R 或 pandas 写操作指向受保护路径 | 实际存储权限与写入目标 |
| BSA-11 | R 分析集筛选条件改变 | 纳入与排除的记录数及理由 |
| BSA-12 | R 或 Python 分母定义改变 | 统计单位、重复记录、标识缺失情况 |
| BSA-13 | dplyr 或 pandas 合并键、连接方式改变或唯一性约束放宽 | 重复键、未匹配比例与合并后行数 |
| BSA-14 | R 时间窗口阈值、单位或边界改变 | 界内、界上、界外的对照值 |
| BSA-15 | pandas 分析列新增或改变填补策略 | 填补前后的非缺失数与统计量 |
| BSA-16 | R 明确指定的多重比较校正方法改变 | 比较集合、预设方法及依据 |
| BSA-17 | Surv 时间、区间、起点或删失类型改变（含 `event_source`/`censor_source`/`tte_source` 的 `date`） | 时间单位、来源字段和区间边界 |
| BSA-18 | 事件表达式、CNSR 推导或 `event_source`/`censor_source`/`tte_source` 的 `censor`/`filter` 改变 | 预设映射及分组事件、删失和缺失计数 |
| BSA-19 | 生存模型响应项、公式或 `coxph` 拟合选项（`ties`/`weights`/`subset`/`na.action`）改变 | 协变量、交互项、分层及模型拟合规范 |

## 复现合并扩行

运行 python3 -B -m biostat_audit examples/merge.diff。左右表各有三条记录，键值对均为 (1, 1)、(1, 2)、(2, 1)。原来按两个键连接得到 3 行。删掉第二个键后，第一组各有两行，互相匹配产生 4 行，加上第二组的一行，共 5 行。合并键、连接方式和唯一性校验同时改变时，报告合并成一条 BSA-13。可以在安装 pandas 和 NumPy 的环境中运行 python3 -B -m evaluation.semantics 验证。

## 怎样解读

- 退出码 0 表示完成报告，退出码 2 表示输入、策略或处理出现错误。不要把退出码 0 当作审查通过。
- 先看汇总状态，再看每项记录。review 表示需复核，needs_context 表示证据不足，no_signal 仅限本次已解析片段和已支持的规则。即使汇总是 review，也要检查同名布尔字段 needs_context 和各条观察结果。
- 定位依照输入补丁中的文件顺序。报告省略源代码和文件名。请在受控位置另存输入、可信提交、策略、工具版本及人工决定。摘要只能辅助比对内容。
- 默认将 inputs/ 当作受保护目录，将 frame 和 df 视作 pandas 数据帧变量名。可以重复传入 --protected-root 和 --frame 替换这两组默认值。路径按目录段匹配，不跟随符号链接。
- 可重复传入 --filter-name、--window-name、--denominator 和 --analysis-column，分别替换默认的筛选变量 keep / eligible、时间变量 in_window、分母变量 denom / denominator 和分析列 score。未配置的展示列不纳入填补检查。
- R 使用有限的词法识别，Python 使用抽象语法树。跨片段移动、动态调用、别名遮蔽、非标准求值和不完整上下文都可能影响结果。请检查报告所列的未解析片段。同一条件里出现时间窗口时优先报 BSA-14。动态参数可能需要人工补充证据。
- 建议向复核人提供不含真实数据的最小复现样例。不要在公开仓库提交真实研究记录或受限材料。

## 评测与限制

原有 120 个合成案例覆盖前 16 条规则，48 个应提示、48 个应静默、24 个应请求上下文。逐条核对规则、状态和额外提示后，全部与预设标签一致。来自 6 个公开项目的 10 条语句摘录也与预设标签一致，仅涉及 4 条规则。标签由项目方拟定，尚未经过独立专家盲评。

另有 [48 个合成生存分析案例](../evaluation/survival-results.csv)，包含 18 个应提示、18 个应静默和 12 个应请求上下文的例子；新版 48 个判断均符合预设（旧版仅匹配 18 个静默对照），所有合成案例共 168 个。

[Pharmaverse 历史提交评测](../evaluation/pharmaverse-results.csv)选取了 `admiral` 的 5 次提交和 `tern` 的 15 次提交。[完整报告](evaluation.md#pharmaverse-historical-commit-replay)提供逐文件结果和复现步骤。

- 13 条摘录覆盖生存时间、事件编码和模型公式，另 7 条覆盖测试跳过、容差、缺失值、随机种子、筛选和连接。
- 20 条摘录均符合预设标签，其中 9 条应复核、8 条应静默、3 条应请求上下文。
- 同一批 121 个原始差异块中，严格模式直接解析 32 个。默认模式用补丁内的语法边界恢复了 89 个，合计由 **102/121 提升到 121/121**，完整解析的文件由 **14/20 提升到 20/20**。复跑时只提供 20 份提交 JSON，无需完整源码。
- 用固定源码和补丁重建 20 对本地 Git 快照后，整文件模式解析了 **20/20** 份文件，判断和行号均与完整上下文回放一致。11 份仍需补充语义信息。解析覆盖率与规则准确率应分开解读。

`paired-3` 新恢复的 19 个差异块包含 6 个参数列表、5 个函数签名、4 个包名前缀改动、2 个函数拆分边界和 2 个跨测试块的管道改动。扫描器保留可见改动和原始行号。缺少调用方且证据不足，或函数跨片段移动时，报告会给出 `scope` 复核提示。格式调整未改变参数时无需这项提示。

同一批短补丁与整文件的顶层状态一致率从 **18/20 提升至 20/20**。两边均有 6 份 `review`、8 份 `needs_context`、6 份 `no_signal`。单独检查 `needs_context` 标记，两边都是相同的 11 份文件，其中 3 份同时触发了 `review`。

- 第 2 份补丁中，两处函数默认值、转发的参数、Cox 模型摘要和两处百分比表头一致。3 条提示转为 `confidence-default` 证据，状态为 `no_signal`。复核时仍需确认运行时是否覆盖默认值。
- 第 4 份补丁中，同名 Cox 模型赋值在两个函数拆分片段之间唯一配对。旧第 248 行与新第 215 行触发公式、时间和事件三项复核。多处候选拟合仍需人工确认。

全部 24 条 `review` 的规则和新旧行号一致。计入每条上下文提示及顺序后，完整列表一致率为 **17/20**。第 3、4、11 份仍有[提示差异](evaluation.md#how-the-two-inputs-differ)。可用相同提交 ID 配合 `--whole-file` 核实。以上结果来自已知回归样本，尚未经过独立盲评。

仅用提交 JSON 复现时，运行 `python3 -B -m evaluation.pharmaverse CACHE --patch-only --check`。输入准备见[复现步骤](evaluation.md#reproduce-the-pharmaverse-replay)。

### 另 10 份通用公开补丁的修复前后对照

| 解析范围 | 修复前 | 修复后 |
| --- | ---: | ---: |
| GitHub 原始差异块 | 18/30 | **30/30** |
| 原始补丁中所有差异块均能解析的文件 | 5/10 | **10/10** |
| 补足完整文件上下文后可解析的文件 | 10/10 | **10/10** |

默认模式直接解析 18 个差异块。另 12 个差异块利用新旧两侧一致的未修改边界恢复结构，包括 6 个 Python 片段和 6 个 R 测试块。没有读取完整源文件来补齐默认输入。使用 `--strict-context` 可关闭此机制。报告的 `boundary_recovery` 记录恢复方式和位置。它无法还原片段外的真实作用域。

默认与完整上下文复测的规则、判断和新行号一致。第 10 份补丁中第二条断言的旧行号在默认模式为 47，完整文件中存在函数改名，无法唯一配对。两种模式都要求复核新文件第 52 行。

复测沿用相同的 10 份源文件、原始补丁及扩展补丁，逐项核对了 SHA-256。解析器现在支持反引号包裹的 R 名称和使用自定义分隔符的原始字符串。引号未闭合、原始字符串结束符不匹配或语句块被截断时，仍会请求补充上下文。

- 第 4 份 infer 补丁含带空格的字段名。删除的是文档里的种子示例，完整解析后没有触发提示。
- 第 8 份 httr2 补丁含反引号名称和原始字符串。完整解析后，测试跳过条件仍有多种可能对应关系，需按 BSA-01 复核。
- 第 10 份 SciPy 补丁有两处断言使用运行时容差，仍需按 BSA-04 复核实际取值。

完整上下文下，3 份文件触发复核提示，2 份需要补充证据，5 份未触发提示。10/10 仅衡量这批文件的解析覆盖率。原始文件补丁没有逐项专家标注，无法据此推算真实项目的误报率或漏报率。

按[复现说明](evaluation.md#reproduce)准备本地缓存后，运行 `python3 -B -m evaluation.coverage "$cache" --check`，可核对输入摘要、解析数量、规则提示及补充材料请求。

[逐条结果](../evaluation/results.csv) · [分规则指标](../evaluation/metrics.json) · [来源与复现命令](evaluation.md) · [独立复核流程](independent-review.md)
