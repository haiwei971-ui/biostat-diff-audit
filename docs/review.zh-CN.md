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

此外，新增了 **[20 个 Pharmaverse（`pharmaverse/admiral` 与 `pharmaverse/tern`）真实历史提交评测](../evaluation/pharmaverse-results.csv)**（见[完整报告与复现脚本](evaluation.md#pharmaverse-historical-commit-replay)）：
- **规则与仓库覆盖**：5 个提交来自 `pharmaverse/admiral`，15 个来自 `pharmaverse/tern`（20 个不同 commit SHA，零重复），其中 **13 个直接检验生存分析规则（`BSA-17`、`BSA-18`、`BSA-19`）**（涵盖 `coxph` 协变量/分层项删改、`survfit` 时间/事件/分组同步重构、`survival::strata` / `survival::Surv` / `dplyr::mutate(is_event = CNSR == 0)` 命名空间限定静默对照、`admiral::derive_param_tte` 中 `CNSR = !!cnsr_val` 动态注入与 `coxph(formula = as.formula(x))` 上下文请求），其余 7 个检验 `BSA-02`、`BSA-03`、`BSA-05`、`BSA-07`、`BSA-11`、`BSA-13`。
- **摘录对比结果**：在 `--preset cdisc` 下，当前 19 规则扫描器取得 **20/20 精确匹配**（9/9 应提示、0/8 误报、3/3 上下文请求）；生存规则上线前的 16 规则版本（`80f8624`）在同一批输入上仅为 **12/20**（漏掉全部 5 个生存模型正例与 2 个动态生存上下文请求，并在无显式容差的 `expect_equal` 上产生 1 次多余上下文提示）。
- **整文件补丁解析与恢复**：20 份原始 GitHub `-U3` 整文件补丁共 121 个差异块，直接解析 **32/121**，启用默认配对边界恢复后提升至 **73/121**（恢复 41 个差异块，例如 `tern` 成对 Cox 测试全部 **8/8** 差异块完整恢复），补齐固定提交后像（模拟 `git diff -W` 完整函数上下文）后 **20/20 份真实 R 源码与测试文件全部 100% 解析**。`admiral` 与 `tern` 为通用开源 R 包而非具体临床试验受控 TLG 脚本，标签仍由项目方拟定，不能据此外推真实项目误报率或合规结论。

### 同一批文件的修复前后对照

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
