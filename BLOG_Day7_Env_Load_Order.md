# 同一份 .env，一个变量生效一个不生效：`.env` 加载顺序的排查

> 日期：2026-12-15
> 项目：agent lite —— 用 Python 复刻自己的 pi agent 类物
> 阶段：Day 7 —— 配置加载的顺序问题
> 方向：把「文档体检」里发现的行为矛盾，追到一行代码的顺序上

## 一、背景

最近几次给仓库做文档体检，发现环境变量的说明散落在三处、没有汇总，于是补了一张表：`CMD_API_KEY`、`DEEPSEEK_API_KEY`、`AGENT_SESSION`、`AGENT_LITE_NODE`、`AGENT_LITE_PLAYWRIGHT`，逐个对着源码核对。

核到 `AGENT_SESSION` 的时候发现了不对劲。

## 二、现象：同一份 .env，两套行为

这个变量是给 `--session` 当默认值用的：不想每次敲参数时，在 `.env` 里写一行 `AGENT_SESSION=abc123`，启动就自动恢复那个会话——听起来很自然，和写 `CMD_API_KEY` 是同一种用法。

实际行为是：`CMD_API_KEY` 写进 `.env` 生效，`AGENT_SESSION` 写进 `.env` **静默不生效**。没有任何报错，程序正常启动，只是恢复的是最近会话而不是你指定的那个。

用户侧没有任何线索指向原因，只能去翻代码。

## 三、根因：读取和加载的顺序反了

`main()` 的开头是这样的：

```python
def main():
    args = parse_args()          # AGENT_SESSION 在这里被读成 --session 的默认值
    load_dotenv(ENV_FILE)        # .env 到这里才开始加载
    load_dotenv()
```

`parse_args()` 里：

```python
parser.add_argument(
    "--session",
    default=os.environ.get("AGENT_SESSION", ""),   # 读取发生在 .env 加载之前
    ...
)
```

`AGENT_SESSION` 的读取点是参数默认值，发生在 `parse_args()` 里；而 `.env` 在它**之后**才加载。等 `.env` 里的 `AGENT_SESSION` 进入环境时，参数早就解析完了。`CMD_API_KEY` 没这个问题，纯粹因为密钥是在 `load_dotenv()` 之后才读的——同一个 `main()` 里，两份配置一个生效一个不生效，全看读取点排在加载点的前还是后。

## 四、修法：三行重排

把 `.env` 加载挪到参数解析之前：

```python
def main():
    load_dotenv(ENV_FILE)        # 先加载 .env（项目根目录，再兜底当前目录）
    load_dotenv()
    args = parse_args()          # 再解析参数
```

`python-dotenv` 默认不覆盖已存在的环境变量，所以这个重排不改变任何优先级：shell 里显式导出的值、命令行里的 `--session`，都仍然压过 `.env`。改的只是「`.env` 里的值什么时候可见」。

## 五、回归测试本身也出了个bug

写测试时踩了个自己埋的坑。第一版测试这样隔离环境：

```python
monkeypatch.delenv("CMD_API_KEY", raising=False)
monkeypatch.delenv("AGENT_SESSION", raising=False)
```

单跑是绿的，全量跑红了**两个完全无关的用例**。原因：`load_dotenv()` 是直接往 `os.environ` 里写值，`monkeypatch` 追踪不到这种写入，测试结束后这些值就泄漏给后续用例了——比如别的用例再调 `parse_args()`，会把泄漏的 `AGENT_SESSION` 读进去，试图恢复一个不存在的会话。

正确的隔离是整体快照回滚：

```python
with patch.dict(os.environ):
    os.environ.pop("CMD_API_KEY", None)
    os.environ.pop("AGENT_SESSION", None)
    cli.main()
```

`patch.dict` 会在 `with` 块结束时把整个环境恢复原样，`dotenv` 写了什么都能收回来。

另外做了一个变异验证：把加载顺序临时改回旧序，新测试必须变红——它确实红了（`session` 是空的）；恢复修复后全量 427 个用例全绿。**抓不住旧顺序的回归测试等于没有**，这一点上宁可多跑一遍。

## 六、顺手撤回了一个误判

之前审查代码时，我一度把 `tui.py` 里这个分支当成死代码：

```python
elif reason in ("aborted", "max_iterations"):
```

理由是轮数上限早已移除（Day 2 里那个 10 轮上限），循环不会再产出 `max_iterations` 这个值。动手前多查了一步：`runtime_status` 是**随会话持久化**的，旧版本保存的存档里可能还存着这个 reason——所以它不是死代码，是旧存档的兼容分支，现写法本来就对，一行都不用改。

这条记下来是因为它和本文主题是同一件事：**结论要落在验证上，不要落在推断上**。配置顺序的 bug 靠对比「读取点」和「加载点」的位置坐实；「死代码」的判断靠追一遍数据的来源和去向坐实或推翻。

## 七、现状

修复随回归测试合入；`.env.example` 补了 `AGENT_SESSION` 的注释示例。写进 `.env` 的 `AGENT_SESSION` 现在真的生效了——和 `CMD_API_KEY` 一个待遇。
