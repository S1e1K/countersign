# Countersign

[English](README.md) · [中途改单](benchmarks/packing/README.md) · [并行修复](benchmarks/repairs/README.md) · [技能入口](skills/countersign/SKILL.md) · [独立引擎 · R39](skills/countersign/engine/README.md)

**多智能体编排与增量调度**

按依赖关系分配任务，按版本验收结果。需求变更时，精确撤回失效分支，保留其余并行进度。

## 局部重派 · Token 中位数降低 33.3%

[三轮配对实验](benchmarks/packing/README.md)中，三个站点并行处理订单，执行期间只有一个站点收到修订。与整批重启相比，每轮模型调用从 6 次降至 4 次，两种策略均通过全部验收。该结果衡量同一系统的两种重派策略。

多智能体协作调度。对阵 Superpowers，[三轮并行修复](benchmarks/repairs/README.md)，Token 用量中位数少了 **45%**，耗时中位数少了 **12.7%**。

## 项目安装

```sh
npx --yes skills@1.11.0 add S1e1K/countersign -p -a codex --copy -y
```

在项目中开启新会话即可调用。Claude Code 用户将 `codex` 换为 `claude-code`。

项目内调用 `$countersign`，提供交付目标、验收条件与可用权限。默认由主智能体独立执行。允许并行时，说明可用人数和优先指标。可选本地工具使用 Python 3.10+ 标准库。

## 编排策略

| 环节 | 机制 | 执行结果 |
| --- | --- | --- |
| 路由 | [预算约束与历史配对](skills/countersign/references/routing.md) | 按总 Token、延迟或双指标筛选可行方案 |
| 派发 | [证据裁剪](skills/countersign/references/context.md) | 按文件、行段或结构化字段限定输入 |
| 变更 | [依赖失效传播](skills/countersign/references/decisions.md) | 撤回过期委派，保留仍有效的产物 |
| 验收 | [跨文件复核](skills/countersign/references/review.md) | 对齐共享字段，记录证据和最终交付版本 |

## 性能边界

[并行修复对照](benchmarks/repairs/README.md)中，双方都必须派发任务。三轮测试中，Countersign 相较 Superpowers 并行流程，Token 中位数降低 **45.0%**，用时中位数降低 **12.7%**。两组各用 1 名和 3 名助手，单人基线在这道题上最快且用量最低。

[单人模式](skills/countersign/references/solo.md)可配合 [Catchword](https://github.com/S1e1K/catchword) 复用状态。[本地执行器](skills/countersign/references/run.md)支持离线预览。调用[外部客户端](skills/countersign/references/clients.md)须明确授权数据范围。记录以明文保存在本机，同一系统账户下的进程共享访问能力。

离线自检

```sh
python -B .agents/skills/countersign/scripts/cs.py doctor
```

## 调度策略

[Superpowers](https://github.com/obra/superpowers/blob/main/skills/dispatching-parallel-agents/SKILL.md) 提供独立任务的并行分派流程。Countersign 把调度延伸到执行中的版本控制，支持局部重派、跨文件一致性检查和交付记录回放。

© [XKX](https://kexiangxiong.com)
