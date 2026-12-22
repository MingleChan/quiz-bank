# 智能考点提取与考试题库生成器

**exam-question-generator · v1.0.2**　把一份或多份本地资料变成可核查的选择题、模拟试卷、Excel 和单文件刷题页。默认使用中文。原文、逐项判据、推导与审核状态分别保存。

Codex 等支持 SKILL.md 的 Agent 负责语义提取、命题、复核、补题与最终判断。Python 负责本地读取、规划、原句匹配、审核对照和导出。无需模型 API 密钥或额外付费服务。脚本没有文档上传逻辑。使用云端 Agent 前仍须确认单位允许在该宿主中处理材料。

## 安装

需要 Python 3.11 或更高版本，推荐 3.12。将安装包放到当前目录。以下命令针对首次安装，升级前请备份已有同名目录。也可解压至项目的 .agents/skills 目录，仅供该项目加载。目录下应直接包含 SKILL.md，避免多套一层。

### Linux

```bash
mkdir -p "$HOME/.agents/skills"
python3 -m zipfile -e exam-question-generator-v1.0.2.zip "$HOME/.agents/skills"
cd "$HOME/.agents/skills/exam-question-generator"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/cli.py --help
```

### Windows PowerShell

```powershell
$Skills = Join-Path $HOME ".agents\skills"
New-Item -ItemType Directory -Force -Path $Skills | Out-Null
Expand-Archive -LiteralPath .\exam-question-generator-v1.0.2.zip -DestinationPath $Skills
Set-Location (Join-Path $Skills "exam-question-generator")
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\cli.py --help
```

可选安装本机 Tesseract 并配置 PATH，中文用 chi_sim 或 chi_tra，英文用 eng。未装时仍能解析文本层，图片和扫描内容进入异常清单。输入文本用 UTF-8。重启 Codex 或新开任务，确认技能选择器出现本技能。其他宿主可把完整目录置于其技能搜索路径。

## 在 Codex 使用

在资料项目中调用，上传或引用可读取的本地路径。示例提示词：

- `$exam-question-generator 根据 ./培训材料 自动确定题数，联合读取目录内的规范和补充条款，列出冲突，交付 Excel、试卷和离线练习页。`
- `$exam-question-generator 从 总线.pdf 物理第 12–48 页出 40 题，单选 70%，多选 30%，优先覆盖强制性要求。原文不足时说明缺口。`
- `$exam-question-generator 从 guide.docx 的“安装”与“升级”章节出题，排除“历史版本”，每题五项，多选采用部分得分。`
- `$exam-question-generator 继续上次 .work，原材料已更新，重新检查引用和复核记录，输出到 output-v2。`

### 配置

使用安装目录的 config.yaml 作为默认值。自然语言覆盖由 Agent 解析成任务专用 YAML，CLI 通过 --config 接收局部覆盖。对每个阶段传相同配置。下面的文件只覆盖三个分组。

```yaml
generation:
  mode: fixed
  total_questions: 40
  single_choice_ratio: 0.7
  multiple_choice_ratio: 0.3
difficulty: {easy: 0.25, medium: 0.5, hard: 0.25}
scoring: {multiple_choice_mode: partial}
```

|字段|默认与约束|
|---|---|
|language|zh-CN，控制 Agent 写作语言；界面与固定表头为中文|
|generation.mode / total_questions|auto 配 null，fixed 配正整数|
|single_choice_ratio / multiple_choice_ratio|0.6 / 0.4，合计 1|
|min_options / max_options|4 / 5，可在 3–6 之间设置|
|difficulty|easy / medium / hard 为 0.3 / 0.5 / 0.2，合计 1|
|coverage|P0–P3 分别为 1、1、0.9、0.5，可设 0–1|
|weights|P0–P3 分别为 8、4、2、1，均为正整数|
|quality|require_source、require_original_quote、require_option_explanation、require_answer_review 均为 true，allow_external_knowledge 为 false。正式导出禁止关闭这些保护。max_retries 默认 3，可设 0–10|
|scoring.multiple_choice_mode|strict 严格全对得分，partial 按（选对数减错选数）除以正确数，最低 0|
|output|excel、markdown、html、json、quality_report、coverage_report 默认均开。markdown 控制 01、03、04、08。至少开启一种输出|

## 可复现工作流

下列命令在 Skill 源码根目录执行，python 指安装好依赖的虚拟环境解释器。用户通过 Agent 调用时由其执行全流程。只运行 scan 不会自动产生语义题目。

```bash
python scripts/cli.py scan docs/ --work .work --batch 8
# Agent 逐块写 fact-batch.json 后重复提交，直至无 TODO
python scripts/cli.py record fact-batch.json --work .work
python scripts/cli.py next --work .work
# Agent 归并 facts.json，写 .work/knowledge.json
python scripts/cli.py plan --work .work
# Agent 汇报考点统计与建议题数，等待用户确认建议题数或输入自定义数量
python scripts/cli.py confirm --work .work          # 接受建议；自定义数量用 --count N，改回自动用 --auto
# Agent 按更新后的 plan.json 写 .work/questions.json
python scripts/cli.py blind --work .work
# 复核者只看 blind.json，写 .work/reviews.json
python scripts/cli.py audit --work .work
# 复核 checks.json 并补题，必要时重复 blind 和 audit，完成 .work/global.json
python scripts/cli.py export --work .work --out output
```

scan 可指定多个路径、--include 标题、--exclude 标题、--pages 2-6（PDF 或 PPTX）及 --refresh。工作区含原文和答案，请限制访问。相同路径再次 scan 会检查文件哈希，复用未改块。工作区与输入、输出目录分开。导出时拒绝覆盖非空目录。数据契约见 [规则入口](SKILL.md)、schemas 和 examples/author。所有命令在本地运行，错误时检查退出码与提示。

### 输出与练习

**升级旧项目**　先按原范围重新运行 `scan`。旧解析索引不能直接续跑，未变化的来源仍可复用已有事实。按 `fact_index.json` 核对每条事实。同一块含多条事实时，在考点中填写 `fact_ids` 数组。未归并的事实须在 `excluded_facts.json` 中逐条注明理由，键为事实 ID，值为非空说明。修改证据后应重新复核相关题目。

01 考点清单、02 考试题库.xlsx、03 模拟试卷、04 标准答案及原文出处、05 离线刷题系统.html、06 考点覆盖率报告、07 题目质量审查报告、08 文档解析完整性报告和 data 下五份 JSON。Excel 可从总览右侧链接切换表，溯源表一行对应一个选项的一处依据。覆盖率只涵盖识别并确认的有效考点。

Excel“质量审查报告”按“记录类型”区分历史和当前结论。导入考试系统请使用“考试系统导入模板”。超过 32767 个 UTF-16 代码单元时，单元格标有“请勿直接导入”，改用 `data/questions.json` 全文或按行拼接“长文本”中的片段。

解压示例包，打开 05 文件即可练习。可勾选一个或多个输入文档（未勾选表示全部），并与章节、考点、难度、优先级、错题或收藏组合筛选。调整后点“随机组卷并开始”。随机组卷只改变抽到的题目及题序，允许再次抽到相同题序。**每道题的选项始终按题库原序排列**，字母与试卷、答案册、Excel 和解析一致。

- 整卷交卷后通过题号回看，逐题练习提交当前题后看解析。有未答题时先确认，未答按零分计入卷面，单独标记，不写入错题或掌握度。错题连续两次全对移出。
- 同一标签页刷新后可恢复选中文档、题序、选择、题号、计分方式和计时。正在进行的试卷使用 sessionStorage，关闭标签页可能丢失。计时包含离开页面至返回的时长。
- 成绩、收藏、笔记和主题由浏览器保存在本机。同一存储范围内的标签页共享学习记录，分别保留当前试卷。同一笔记同时编辑时以最后一次保存为准。导入同版本记录会替换本机学习记录，不导入试卷进度。换设备或移动文件前请先导出。浏览器禁用存储时，请在刷新或关闭前手工导出。

仅需兼容原版混合题型时运行 `python scripts/legacy.py old.json practice.html`。保留原版零基答案下标、填空、简答、判断、笔记与比例计分，ref 在选择题表示出处，在简答题表示参考答案。此入口不执行正式题库审核。见 [上游差异及授权](THIRD_PARTY_NOTICES.md)。

兼容版按题库内容指纹隔离记录。旧文件没有指纹时，保留原浏览器记录，请用原文件回看。交卷后才可导出，CSV 的最后一列为出处。简答自评可反复勾选和撤回，修改只影响相应作答的成绩和统计。

### 示例与测试

```bash
python examples/replay.py --out sample-output
python -m unittest discover -s tests -v
python -m pip install playwright
# 若系统没有 Chromium 或 google-chrome，安装 Playwright 的浏览器
python -m playwright install chromium
python tests/browser.py sample-output
```

回放只使用随附的两份规范和当次 Agent 保存的真实编审记录。修改题目或原文会令校验失效，需要重新编审。完整结果见 [TEST_REPORT.md](TEST_REPORT.md)。

## 已知边界与建议

- 无法从字符匹配证明蕴涵关系，语义重复、隐含前提和冲突需 Agent 核查。无隔离时记录 self；高风险考试建议由专业人员终审。审核文件是本地记录，不提供防篡改签名。
- 解析聚焦正文与常规表格。PDF 多栏和断行、Office 页眉页脚、嵌套表格、批注、绘图、复杂公式或嵌入对象可能缺失或错序。识别出的异常单列，无法保证所有漏读都能被检测。XLSX 支持常用小数、百分比、补零和千分位格式，保留底层值和格式。公式、错误值及无法可靠还原的数值格式待核，不运行宏或重算。优先提供原生文本和清晰版本标识。
- 长文档按批处理，当前全局题干相似度检测为两两比较，超大题库会较慢。移动段落或改版本会产生新 ID。后续可增加版面识别、跨版本位置迁移及语义候选索引。
- 单文件 HTML 含答案数据，适合离线自测，不具备防作弊能力。正式发卷请只分发 03。浏览器策略可能限制本地文件、存储或下载。当前未提供 Word/PDF 试卷、自适应训练或其他 P2 功能。
