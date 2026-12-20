# Countersign

[English](README.md) · [逐轮实测](benchmarks/field.md) · [使用规则](skills/countersign/SKILL.md)

一件事交给两个人做，末了我还得在中间传半天话。早知如此，倒不如我自己来。

所以我给 Countersign 定了个规矩。谁接下这件事，谁就负责到底。能自己做完的，自己做。确实值得分工，负责人也领一份活，最后把各处接起来，亲自验一遍。

## 装在当前项目

```sh
npx --yes skills@1.11.0 add S1e1K/countersign -p -a codex --copy -y
```

重新打开项目会话，直接把任务和验收要求交给 Countersign，说明是否允许分工。派给谁、给他看什么、哪几处该返工，都由负责人处理。平时直接对话即可。需要用到本地脚本时，准备 Python 3.10 或更高版本就够了。

用 `npx --yes skills@1.11.0 update countersign -p -y` 更新。

## 接着上回做

前面的事，负责人得记得。后来接手的人未必需要从头听一遍。

哪句话还作数，哪句话已经收回，手里这一页要改到什么程度，依据在哪儿。把这些交代清楚，就可以动笔了。再碰上改动，先核对手里的版本。对得上，只说改了哪几处。对不上，补齐他眼下要用的那一份。

- [分发材料与收稿](skills/countersign/references/context.md)只带上各自需要的原文。一处返工，其余有效的稿件照旧保留。
- [异地协作与验收](skills/countersign/references/protocol.md)核对交回来的版本，再检查最后装到一起的文件。
- [核算投入与贡献](skills/countersign/references/accounting.md)逐人记录用量，撤回各自改动，看看有哪些验收项会重新失败。

工具不会自己翻阅聊天记录或启动其他模型。能否分工取决于使用环境。向外部服务直接投递，需要另行授权并明确执行发送操作。

## 什么时候值得分工

把六个模块交给三个人，程序统一收稿和检查，用时约是同样做法下单人的一半，Token 仍要花两倍多。换成查阅新旧源码，让三个人分别看自己要用的现行内容，输入量比每人从头读一遍少了约一半。

我把[单人的成绩](benchmarks/field.md)也留着。多叫来一个人，到底帮了多少忙，总该有个参照。

## 两件工具放在一处

也可以在 Codex 里订阅 XKX 目录，按需安装。另一件工具 [Colophon](https://github.com/S1e1K/colophon) 用来检查网站交付包。

```sh
codex plugin marketplace add S1e1K/countersign
codex plugin add countersign@xkx
codex plugin add colophon@xkx
```

用 `codex plugin marketplace upgrade xkx` 刷新目录。每件工具选一种安装方式即可。刷新目录后，另行核对已安装的版本。

© [XKX](https://kexiangxiong.com)
