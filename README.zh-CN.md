# Countersign

[English](README.md) · [中途改单](benchmarks/packing/README.md) · [并行修复](benchmarks/repairs/README.md) · [技能入口](skills/countersign/SKILL.md)

若是请了两个人帮忙，自己却在中间传了一晚上的话，还不如我一个人做。

我更在意另一件事。活干到一半，我改了主意。这句话该告诉谁？已经做好的那些，还有多少能留下？

## 安装

```sh
npx --yes skills@1.11.0 add S1e1K/countersign -p -a codex --copy -y
```

在项目里新开一个会话，用 `$countersign` 说清要做什么、怎样算交付、是否允许分工。赶时间、想省 Token，或要求[两样都省](skills/countersign/references/routing.md#require-both-gains)，直接说就行。负责人分工、收件、验收、退修。你只和他对接。

使用 Claude Code 时，把安装命令里的 `codex` 换成 `claude-code`。手动安装请保留完整的 `skills/countersign` 目录。对话里可以直接用，本地工具需要 Python 3.10 或更高版本，只用标准库。按上面的方式安装到 Codex 项目后，可以在本机验一次。

```sh
python -B .agents/skills/countersign/scripts/cs.py doctor
```

自检会中途改一次要求，挡住旧稿，收下另一份仍然有效的结果，再把验收件从磁盘读回来。全程不调用模型。

## 改了主意以后

- **一个人负责到底。** 负责人也干活。每份文件只有一个人写。能各自完成、又值得并行的部分，才交给别人。
- **只通知受影响的人。** 交给接手者的是当前有效的要求和他用得上的材料。旧依据撤回，依赖它的结论跟着重新检查。其他人照常交稿。迟到的旧稿不能顶掉新稿。
- **见面时再对一遍。** 两份记录各自记着同一件事，就让两边交稿时各报一次。程序核对两边的数。对得上，还要防着两个人一开始就看错了同一处。余下的疑点再请别人看。
- **小事一个人做。** 上次验过的部分可以留下。常做的任务，可以根据本地成对的验收记录选人数。程序不会为了积累数据额外调用模型。

## 多叫一个人，值不值

我在大家动笔以后，[改了一个数字](benchmarks/confirmation/README.md)。十八个问题，每一题都要答对，还得指出在哪个文件、哪个函数里。两个人分开写，好处是只用撤回一份。和整单重做相比，耗时中位数少了 **13.0%**，Token 中位数少了 **11.2%**。三轮都是两样一起省。

可要是一个人也知道这个数马上就定了呢？

我把同样精简过的材料分给两组。一个人等了一秒再动笔，算上这一秒，**9.25 秒，23,085 Token**。两个人先做能定的部分，等数字一到就开第二份，**7.73 秒，32,943 Token**。

这一秒，我愿意等。

常做的事，可以让程序照记录选。先定好最多几人，记作 N，负责人也算在内。用 `work --workers N --prefer both`，至少要有三组成对的验收记录，至少三分之二要在同一轮里把耗时和总 Token 都省下超过 5%。总量、中位数和交付质量也得过关。证据不足，就一个人做。

| 我还试了什么 | 结果 |
| --- | --- |
| [一张装箱单，改了两次](benchmarks/packing/README.md) | 三个人，一个人，再三个人。三阶段从 34.38 秒缩到 24.34 秒，用了 2.13 倍的 Token。 |
| [先做完的人接着收尾](benchmarks/closing/README.md) | 两道工序重叠了 7.84 秒。提前知道谁活少，顺手交给他，时间和 Token 还能再省。 |
| [两边都得分工的修复题](benchmarks/repairs/README.md) | Countersign 找了一名助手，Superpowers 的并行分工技能找了三名。前者的 Token 中位数少了 45%。最快的还是独立做的人。 |
| [给写手精简开工说明](benchmarks/release/README.md#reduce-startup-context-for-both-sides) | 两人 40.40 秒，单人 58.72 秒。两人光输入就比单人全部用量多。 |
| [换一道更大的修复题](benchmarks/release/README.md) | 在代码库里直接做，分工比单人快，Token 却是 3.72 倍。多出来的用量里，87% 来自各人第一步之后的输入。 |

每种条件只跑了三轮。[题目、判卷器和逐次记录](benchmarks/README.md)都在，交稿失败和计时中断也留着。

## 给负责交付的人

[从文件开始](skills/countersign/references/run.md) · [中途改要求](skills/countersign/references/decisions.md) · [排期与预算](skills/countersign/references/routing.md) · [交叉检查](skills/countersign/references/review.md) · [核算贡献](skills/countersign/references/accounting.md)

本地入口可以离线预览一份文字需求和一个专用文件夹。直接派单要明确指定客户端，确认有权分享选中的材料，并且已经登录受支持的订阅客户端。先看[权限与限制](skills/countersign/references/clients.md)。本机记录含明文，同一系统账户下的进程仍可能读到。生成的文件要独立验收后才能交付。

## 再写一遍之前

我有时也想把稿子多交给一个人看看。怕的是他改对了一行，顺手又改错了另一行。

先把[验过的和还欠的](skills/countersign/references/triage.md)分开。`cs.py triage` 留下依据仍在的部分，指出下一次值得做的检查。`cs.py replay` 用同样多的名额比较两种分法。改好了几份，改坏了几份，两边都错过了几份，分开记。没跑过的结果，留空。

## 三件工具

[Catchword](https://github.com/S1e1K/catchword) 负责接档，Countersign 分工，[Colophon](https://github.com/S1e1K/colophon) 验收交付包。三件工具共用一份[目录](.agents/plugins/marketplace.json)。

## 只递过去需要的几行

三道查阅题里，[按行派发](skills/countersign/references/context.md#pin-a-passage)把材料从 **10,699 Token 减到 1,203**。两组共六份答案全部正确。计入缓存输入，执行者总 Token 减少 8.4%。定位行号和协调成本另计。

© [XKX](https://kexiangxiong.com)
