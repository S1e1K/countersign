# Countersign

**协作与验收** · [English](README.md)

同一份稿件退回两次，协作者发来了第一轮的回复。又或者，审过的文件和最后合入项目的文件差了一行。怎么在交接时发现？

每次发单都有独立的 `packet_id`。每次验收都要对应本任务、本轮和这批文件的 `review_id`。即使重交的内容完全相同，也要重新核对本轮依据。整合后还能把项目中的文件和验收稿逐字节比对。

## 什么时候值得分工

只设一位总负责人对接用户、决定范围和最终交付。默认直接分给执行者。需要合并至少两份独立成果时才设一层组长，组长必须有自己的交付文件。每个文件只有一位负责人。

先按[计划格式](references/protocol.md#team-plan)填写估时，运行 `python scripts/dispatch.py plan project --spec ../plan.json`。只有分工能缩短预计历时、总工时不增加且有独立任务时才建议组队。加 `--commit` 将合格计划写入空项目。工具不会自动启动协作者。

从 `first_wave` 开始。用 `board project --reviewer 负责人代号` 看直属任务，省略负责人则看总负责人面板。下级未通过验收或验收稿被改动，上级就无法通过复核。遇到返工，用 `revise project task --note ../changes.txt --only 文件名` 只退回有问题的文件，合并后重新检查整单。可复跑[交接数据量实验](benchmarks/README.md)。

## 从本地开始

Python 3.10 或更高版本，只用标准库。默认通过 JSON 文件交接，无需账号、密钥或常驻服务。主审负责拆分任务、复核内容和整合，协作者只收到选定的任务包。

[任务书和回稿格式](references/protocol.md) · [技能入口](SKILL.md) · [跨进程测试](tests/test_cli.py)

### 一次交接

在仓库根目录运行。将 `project` 和 `task` 换成你的项目号和任务号，任务书、回稿和验收依据请放在仓库外的私有目录。

```sh
python -B scripts/dispatch.py create project task --spec ../task.json
python -B scripts/dispatch.py issue project task
python -B scripts/dispatch.py receive project task --reply ../reply.json
python -B scripts/dispatch.py status project task
```

`issue` 把任务包写入任务目录并输出到终端。检查它包含的上下文和旧稿后，只把这份包交给授权的协作者。重复读取待回复的任务包会返回同一编号。`receive` 成功只表示收稿流程完成，务必读取返回的 `phase`。

| 当前状态 | 下一步 |
| --- | --- |
| `waiting` | 等待匹配编号的回稿。错误编号不会消耗本轮 |
| `failed` | 看检查结果，用 `revise` 汇总返工要求 |
| `review` | 审阅原文并独立验证。接受、退回或接管 |
| `accepted` | 已存验收稿和依据。整合前后分别核对文件 |
| `blocked` 或遗留的 `running` | 核查调用状态及费用，避免重复派单 |
| `takeover` | 主审接管，单独记录补做的工作 |
| `done` | 已登记整合结果。接管结单不会生成虚假的验收稿 |

### 验收和整合

```sh
python -B scripts/dispatch.py accept project task --review ../review.json
python -B scripts/dispatch.py verify project task
python -B scripts/dispatch.py finish project task --against ../target --note ../result.txt
```

`accept` 检查验收编号和逐条依据，重新读取候选文件，单独保存验收副本。整合由主审执行。`--against` 只读核对指定目录中的约定文件，允许额外的项目文件。若还需二次编辑，请单独记录差异并复测。

## 适用边界

- 一个任务处理一组小型文本文件。规则能核对文件名、关键词、长度、JSON 和 Python 语法。判断内容是否正确仍由主审负责。
- 默认任务记录存放在 `~/.countersign/jobs`，包含明文稿件和反馈。摘要帮助发现意外变更，不能防止能改写整个任务库的人伪造记录。
- 默认流程不发起模型请求。可选的 [Claude Code 直连](references/protocol.md#optional-direct-delivery) 需显式授权、绑定工作区并传入 `--send`。该通道有离线模拟测试，未做在线账号验收。未授权的内容不要放入任务。
- 安装成技能时，把仓库按 `countersign` 命名放入技能目录，保留 `scripts` 和 `references`。不需要安装其他技能。

运行 `python -B -m unittest discover -s tests -v`。测试检查错单、过期验收、重放、返工、接管、内容改动、异常中断及隔离规则，全程不联系模型服务。

---

© XKX · [个人展馆](https://kexiangxiong.com/zh)
