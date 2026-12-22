# 生成及补题

CLI plan 在归并考点后输出 plan.json，其中的 recommendation 给出有效考点数、P0–P3 与按输入文档分布、冲突数、核心 P0+P1 最少题数、按覆盖目标计算的建议题数、全覆盖题数、单考点不超 3 题的建议上限及建议题型/难度配比。正式写 questions.json 之前必须先向用户汇报考点统计和建议题数，等待用户确认采用建议题数或输入自定义题目数量。收到确认后运行 CLI confirm 写入 confirm.json 并刷新 plan.json：确认建议或既有配置直接 `CLI confirm`，输入具体题数 `N` 使用 `CLI confirm --count N`（切换到 fixed 模式），改用自动推荐模式使用 `CLI confirm --auto`，可用 `--note` 记录说明。考点、来源或题量/覆盖配置变动时旧确认失效，须重新 plan 并请用户确认；未确认前 blind、audit、export 会被阻断。

plan.json 的 plan 数组是全局任务，point 是建议主考点，type 为 single 或 multi，difficulty 为 easy、medium 或 hard。按目标知识、可用证据和配额分批，题型和难度用最大余数分配。auto 以各级目标向上取整之和作初始预算，多点题达标即可停；fixed 优先 P0、P1。extra 只在能考不同技能时使用。比例和题量不得压过证据，禁止把多选拆成单选或为了满足比例把同一句换写多次。不能命题时换同级有证据的考点并记录偏差。

questions.json 是数组，遵守 schemas/question.schema.json。每题 id 唯一，points 为直接考查的考点 ID 数组（不要只因是背景就计覆盖），stem 给足条件、时点和问题。options 是对象数组，answer 是正确的稳定 ID 数组。explanation 说明解题链。建议每批 5–10 题，保存后 CLI blind 快速核对结构。注意不得覆盖前批题目。

单选恰好一个答案，其余在限定条件下可明确证伪。多选至少两项成立且至少一项错误，逐项判断，不固定正确数。每项独立给出判定原因和原文。easy 考定义、明示参数，medium 考流程、适用条件或区分，hard 用多个前提、临界状态、例外或跨章推导，避免故意写长。对照原文逐题演算，尤其区间端点、先后顺序和不同状态下的例外。
