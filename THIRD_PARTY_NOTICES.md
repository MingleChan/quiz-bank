# 上游分析与授权

基于 [slowburn1701/quiz-bank-page](https://github.com/slowburn1701/quiz-bank-page/tree/f520cf7e703bf89a94cc69c144ddcf419cddad5a)，MIT，Copyright (c) 2026 quiz-bank-page contributors。保留 LICENSE 全文。scripts/legacy.py 和 assets/legacy.html 改编自 build.py 和 template.html。独立编写文档流水线、正式题库引擎及测试。依赖通过 requirements.txt 安装，不随包分发。

|检查项|上游|本版|
|---|---|---|
|README / build.py|ref 文档写出处，实际只保留简答参考答案|旧版选择题也保存和显示 ref，简答仍为参考答案，新版用 evidence|
|parse-guide / SKILL|前段要求拆多选，后段及引擎支持多选；四选项互斥与多选冲突|保留多选，错误项必须有反证；正式题 3–6 项可配，旧版 2–8|
|SKILL / 模板|声称打乱最多 40 次，实际循环无上限；默认比例分|新版和兼容版均固定选项原序；新版使用稳定 ID，默认严格，可选比例|
|解析与审核|手工提取、抽查、可无解析；文档声称打印答案分布，实际只打印题型|七格式、全量逐项回查、复核对比、分布与缺口报告|
|旧模板与 demo|试卷、闯关、收藏、错题、笔记、计时、导出、简答自评、填空|legacy 入口保留；正式模式新增多维筛选、证据折叠、掌握统计、记录迁移；不生成简答填空|
|sample-questions / test_quiz.js|10 题混合示例与 Chrome 交互回归，预期多选部分分|分离旧库，新库用中文规范、真实浏览器和 Excel 回读验收|
