# 给仓库上 CI 的第一周：四连红、两个真 bug 和一条匿名诊断通道

> 日期：2026-12-23
> 项目：agent lite —— 用 Python 复刻自己的 pi agent 类物
> 阶段：Day 8 —— 从零搭 CI，以及它第一个星期抓出来的东西
> 方向：仓库有 427 个测试，却没有任何自动验证，这本身就是 bug

## 一、为什么现在才上 CI

这个仓库的测试一直只在开发机上跑：427 个用例、25 秒全绿。我自己跑当然每次都跑，但测试的存在意义是**在别人改动时也成立**——没有 CI，这句承诺只有我一个人在守。

所以 12 月 18 日加了第一个 workflow：ubuntu + Python 3.12 + pytest，十分钟写完，推送，等结果。

红了。

## 二、第一课：退出码会告诉你该往哪查

第一次失败，退出码是 **2**。pytest 的退出码语义很值钱：`0` 全过、`1` 有用例失败、`2` 是**收集阶段就被打断**——测试根本没跑。22 个收集错误、0.62 秒。

也就是说问题不在测试，在 import。逐层追下去：

```
ModuleNotFoundError: No module named 'httpx'
  ai/providers.py, line 12, in <module>
    import httpx
```

根因：`providers.py` 直接 `import httpx`，但 `pyproject.toml` 从没声明过它。此前一直能跑，是因为 openai 2.x 把 httpx 当传递依赖带进来了——**我用着的版本替我瞒了这个洞**。而 PyPI 上 openai 已经发到 3.x，全新环境装的是 3.x，它不再传递提供 httpx。

修法很朴素：`httpx` 显式声明进依赖。这条教训值得单独记一遍：**直接 import 的包必须自己声明，靠谁的传递依赖都是在赌别人的实现细节。**

## 三、第二课：日志看不见的时候，先造一条看得见的通道

依赖修完，退出码变成 1——这回是真正的用例失败，在 Linux 上。但坏消息跟着来：GitHub Actions 的原始日志要**登录**才能看，我当时没有可用的登录态；本机想复现 Linux 环境又两条路全断（WSL 的虚拟盘丢了，Docker 没装）。

于是改为给 CI 造匿名可读的诊断通道，中间还埋了个自己的坑：

1. 第一版用 heredoc 把解析脚本内联在 workflow 里——**heredoc 的结束符必须顶格**，而 YAML 块标量会保留缩进，Python 收到一段带缩进的脚本直接语法错误，摘要根本没写出来。改成仓库里的普通脚本文件才好。
2. Step Summary 写出来了，但匿名访问者在 run 页还是看不到。最后落到最可靠的一条路：解析 junit 结果后发 `::error title=...` 工作流命令——它会变成 check-run 的 **annotation**，而 annotations 通过 Checks API **匿名就能读**。

这个通道一通，失败名单立刻出来了。

## 四、抓到的第二个真 bug：平台相关的路径解析

两个失败用例都指向 `windows_to_wsl()`：Windows 路径映射成 WSL 的 `/mnt/<盘符>/...`。在 Linux runner 上，`C:\Users\x` 被映射成了 `/mnt//home/runner/work/agent_lite/agent_lite/c/Users/x`——盘符没了，绝对路径被拼进了当前目录。

原因是那行代码用了**平台相关**的 `Path(path).resolve()`：在 Linux 上它按 POSIX 语义解析，`C:` 不是盘符，整个路径被当成相对路径 resolve 进 cwd。这个 bug 在 Windows 上**永远不会暴露**——本机全绿，CI 一上就现形。

修法：显式用 `PureWindowsPath` 按 Windows 语义解析（平台无关的纯路径类型本来就是干这个的），只有相对路径才走宿主 resolve。Windows 行为不变，Linux 归位。

## 五、openai 3.x：包装方式变了，分类要对齐

退出码 1 还有一层：openai 3.x 把**流式传输中途**的 httpx 错误包装成了 `APIConnectionError`（2.x 时裸 httpx 错误会逃逸出 SDK，被 `providers.py` 的 `httpx.TransportError` 分支接住）。用探针确认 `__cause__` 链里保留着原始错误后，分类规则改成：凡由传输层错误引起的中断统一归类为 `stream_transport`——两个大版本行为一致，`retryable` 判定不动（循环重试只依赖它）。

然后用两个 venv 各跑全量：openai **3.74.1** 和 **2.50.0**，都是 427 passed。这才把 `pyproject` 里临时加的 `<3` 上限摘掉。SDK 大版本升级这种事，约束只能保护你一时，适配要用两个版本实测来收尾。

## 六、结果

第一周结束时的状态：

- CI 双平台矩阵（ubuntu + windows），Windows 专属用例不再只能靠开发机；
- `agent_eval` 的 25 例离线自检也进了流水线；
- 过程中修掉两个真实 bug（httpx 隐式依赖、WSL 路径映射跨平台），外加一处 SDK 大版本兼容。

回头看，四连红一点都不亏：**没有 CI 的时候，这三个问题全都安静地埋在"我本机是好的"里面。** 退出码、annotation、Step Summary 这些小事看着琐碎，但排障通道的可见性决定了你能不能在登录态之外把问题定位到底——这一条比任何单个 bug 都更值得先修。
