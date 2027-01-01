# 樱之诗 Steam 十周年版 · 文本 HOOK（H-code + WebSocket 桥）

本仓库记录 **《樱之诗 -于樱之森上飞舞-》Steam 十周年版**（LunaTranslator 的 Artemis64x 能识别引擎但取不到文本的版本）的**非 OCR** 可用 HOOK，并附带一个把 HOOK 到的文本转成干净 WebSocket 流的小桥。

| | |
|---|---|
| 游戏 | `sakuranouta.exe`（Steam AppID 4818880） |
| 已验证构建 | **v1.0.1 / build 27669301**，x64（Steam 2026-12-21 更新） |
| exe | 5,431,880 字节 — SHA-256 `50B56D8D97923A29FEA66CFAB68A951CCDFFF3BA71F1A22E6A24AED6E9948262` |
| 引擎 | Artemis（x64） |
| 可用 HOOK | **`HS65001#-44@14015AFBA`**（context **`1401A5771`**，RDI 指向 UTF-8 当前台词） |
| HOOK 提供方 | [Chenx221/Textractor](https://github.com/Chenx221/Textractor)（`x221Mod` 分支，GPL-3.0）的 `Textractor_260801` 构建 |
| 桥输出 | `ws://127.0.0.1:2333/api/ws/text/origin` |
| 验证环境 | Windows 11 x64、Python 3.12，2027-01-01 |

> 这不是 LunaTranslator 的修复。它记录这个构建上**确实可用**的 HOOK，并提供桥接与复现资料。

## 背景

- [LunaTranslator #2703](https://github.com/HIllya51/LunaTranslator/issues/2703)：正是这个构建——Luna 识别 Artemis、注入 `Artemis64x`、确认引擎，但文本列表为空；hook search 只能搜到静态行、不跟随。2027-01-01 时仍 open（最新 12.1.4.12）。
- [LunaTranslator #2704](https://github.com/HIllya51/LunaTranslator/issues/2704)：该游戏的适配请求（维护者回复上传资源“not runable”）。
- [MeguLit #2898](https://github.com/ilynthn/MeguLit/issues/2898)：独立探针判为 `decode-suspect`，已 closed / Not planned。
- [Textractor PR #1182](https://github.com/Artikash/Textractor/pull/1182)：Artemis x64 hook，未合并；官方 Textractor 只有旧的 32 位 Artemis hook。
- **不使用 OCR**：慢且会认错。

可用方案：Chenx221/Textractor 的 **Artemis** 引擎 hook。它在 RVA `0x15AFBA`（绝对地址 `0x14015AFBA`）插入 hook，报告 H-code `HS65001#-44@14015AFBA`，RDI 为当前 UTF-8 字符串；正常正文线程的 context 是 `0x1A5771`（`1401A5771`）。其它 context（`1401A5C02`、`1401A8611`）是乱码，由过滤器丢弃。

**绝对地址码只绑定上面这个 exe**；游戏更新后可能失效，需要重新验证。

## 快速开始

环境：Windows 10/11 x64、64 位 Python 3.10+（含 `aiohttp`，已在 Python 3.12 验证）、PowerShell 5.1+（已在 5.1 与 7.7 验证）。

```powershell
git clone https://github.com/RIPXE/sakura-no-uta-steam-hook
cd sakura-no-uta-steam-hook

# 1. 下载已验证的 Textractor 构建（本仓库不重打包；会校验 SHA-256；
#    GitHub 连不上时脚本会退到 ghproxy.net 镜像，两种来源都强制校验钉死的 SHA-256）
powershell -ExecutionPolicy Bypass -File fetch_textractor.ps1

# 2. 建独立环境并安装桥的唯一依赖
#    （start_bridge.cmd 优先用 .venv\Scripts\python.exe，所以装进去的就是启动器会用的解释器；
#    需要 64 位 Python 3.10+）
py -3-64 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. 启动樱之诗（Steam AppID 4818880），然后：
start_bridge.cmd
```

`py -3-64` 会选 64 位 Python；没有 `py` 启动器就用你要用的 64 位 Python 建环境（`<path>\python.exe -m venv .venv`）。装进 `.venv` 可以避免依赖被装进 PATH 里另一个 `python`、而启动器最终用了别的解释器。

`start_bridge.cmd` 会自动找 `sakuranouta.exe` 的 PID、检查 `http://127.0.0.1:2333/health`；需要时以隐藏独立进程启动桥，等到注入成功（`injector exit=0`）才报“就绪”。若 2333 已被别的程序占用，现在会立刻说明，不再干等 45 秒超时。`.cmd` 会把启动器的退出码传出去（`0` = 就绪或无需操作，`1` = 失败），脚本化调用可以据此判断。成功时窗口直接关闭；失败时才会 `pause`，方便双击运行时看报错。脚本自己处理失败时可加 `-NoPause` 跳过等待。之后关掉启动器窗口不影响桥。

可选参数：

```powershell
start_bridge.cmd -GamePid 12345
start_bridge.cmd -Python C:\Path\To\python.exe
start_bridge.cmd -NoPause              # 失败时不暂停（脚本化调用）
```

### 直接用 Textractor GUI

已验证路径是 CLI 桥。`Textractor_260801\x64\Textractor.exe` 用同一个 `texthook.dll`，附加 `sakuranouta.exe` 后应当能看到同一条 Artemis 线程：

```text
[2:<pid 相关>:14015AFBA:1401A5771:0:Artemis:HS65001#-44@14015AFBA] <当前台词>
```

如果没有自动插入，用 Textractor 的 hook-code 功能填 `HS65001#-44@14015AFBA`。

> 注意：把同一 H-code 手工插进 Luna 只显示静态标题，**不要把它当成 Luna 修复**。

## 桥做了什么

```text
sakuranouta.exe ──(Artemis hook)──> TextractorCLI.exe ──stdout(UTF-16LE)──> textractor_ws_bridge.py
                                                                              │ text_filter.py
                                                                              ▼
                                     ws://127.0.0.1:2333/api/ws/text/origin  （UTF-8 文本帧）
```

- 启动 `Textractor_260801\x64\TextractorCLI.exe`，发 `attach -P<pid>`。
- 用 `LoadLibraryW` 注入 `texthook.dll`（`inject_textractor.py`，不需要编译器），CLI 随后连接到注入的 DLL。单独运行注入器时也会拒绝非 `sakuranouta.exe` 的目标；遇到 Win32 错误 5 会提示游戏与注入器需要相同权限（游戏以管理员运行时注入器也要提权）。
- 解析 CLI 输出 `[header] text`，只保留 context `1401A5771` 的 `Artemis` 线程。
- `text_filter.py` 清洗文本、去掉界面噪声：
  - 丢弃 `「」（）『』` 缩进样本与只有标记的帧；
  - 行首 ≥2 个标记、或行首是 `YYYY/MM/DD HH:MM` backlog 时间戳的帧视为 backlog/历史（丢弃且**不写入**已读缓存）；台词正文里只是提到日期不会被当成历史；
  - 丢弃连续重复、本会话已发过的行；
  - 选项帧输出为 `【选择】1. ... 2. ...`：用 `known_choices_cn.json`（17 组，只读提取自 Steam 简中脚本）+ 通用兜底切分。若 JSON 缺失、读不了或格式损坏，桥会写 `WARN` 日志、在 `/health` 的 `warnings` 里给出提示，`start_bridge.cmd` 也会打印；选项识别仍退回通用切分，不会因此启动失败。
- 把通过过滤的文本广播给所有 WS 客户端；桥不绑定具体前端（用 WebSocket 客户端验证过）。
- `TextractorCLI.exe` 退出后桥会跟着停止，不会一直空转。只关游戏窗口时 `TextractorCLI.exe` 可能还活着、桥仍占着 2333：用 `POST /shutdown` 停掉，或重开游戏后直接再跑一次 `start_bridge.cmd`（会自动替换旧桥）。
- 桥日志（`textractor_ws_bridge_<pid>.log`）会记录 CLI 原始输出（含台词）用于排查；日志已被 gitignore，按 5 MB 轮转（保留一个 `.1` 备份）；打包分享目录时不要带上日志。队列满时丢最旧的行，并按聚合的 `QUEUE FULL: dropped N oldest line(s) ...`（计数 + 总数）记录，不再每丢一帧写一条，避免帧洪水时日志本身变成额外负担；退出时（包括致命错误路径）会强制 flush 尚未写出的计数，不会把攒批弄丢。`ws_probe.log` 也按 5 MB 轮转。

### HTTP / WS 接口

| 端点 | 用途 |
|---|---|
| `ws://127.0.0.1:2333/api/ws/text/origin` | 订阅清洗后的 UTF-8 文本帧（连上就收，无需先发消息） |
| `GET http://127.0.0.1:2333/health` | `{"service":"sakura-no-uta-steam-hook-bridge","pid":12345,"cliRunning":true,"clients":1,"messages":4,"knownChoices":17,"warnings":[],"queueDropped":0,"lastCode":"HS65001#-44@14015AFBA","lastAt":"2027-01-01T12:16:33","lastText":"..."}` |
| `POST http://127.0.0.1:2333/api/textinput` | 广播测试文本；JSON body `{"text":"..."}`（也接受表单字段 `text`）；`GET` 返回 405 |
| `POST http://127.0.0.1:2333/shutdown` | 停桥 |

桥只监听本地回环，并且**所有端点**（WS、`/health`、`/api/textinput`、`/shutdown`）都拒绝跨站与不透明来源，因此跨站网页不能读文本流、注入文本或关掉桥。允许的调用方是：不带 `Origin` 头的原生工具（curl、PowerShell、Python websockets）；由 `localhost`/`127.0.0.1`/`[::1]` 提供的页面（http/https/ws/wss）；以及 Tauri 本地 webview（`http(s)://tauri.localhost` 或 `tauri://localhost`）。`Origin: null`、空值和 `file://` 来源在所有端点都被拒绝，包括读接口：Chrome 里本地文件页面发的就是 `Origin: null`，而沙箱化的跨站 iframe 发的也是同一个值——所以本地文件前端要连 WS，必须从回环地址（或 Tauri webview）提供，否则会收到 HTTP 403。`textinput` 与 `shutdown` 另外只接受 POST，跨站网页无法用 `<img>`/链接这类简单 GET 触发。

测试客户端与手动喂文本：

```powershell
python ws_probe.py            # 日志写到同目录 ws_probe.log

# 给已连接的 WS 客户端喂一行测试文本
Invoke-RestMethod 'http://127.0.0.1:2333/api/textinput' -Method Post `
  -ContentType 'application/json' -Body '{"text":"测试"}'
```

## 构建绑定与限制

- **只对应这个构建**：H-code、RVA `0x15AFBA`、context `0x1A5771` 与上面的 exe SHA-256 是一套（v1.0.1 / 27669301）。测试时装了官方升级补丁；补丁不改 exe。
- **Textractor 构建固定**：验证使用 Chenx221 fork `dev` release 的 `Textractor_260801.zip`（SHA-256 `86346c71ba961e993b8b40419d8720204ccaf8fe20606bbd267eb765ba2ff2ef`）。更新的构建可能可用，但未验证。
- **不含游戏数据**：只有 `known_choices_cn.json`（17 组短选项文本）和测试里的少量台词；游戏内容版权归原权利方。不需要选项拆分时删掉 JSON，过滤器会退回通用切分；表缺失或损坏时会给出警告（桥日志、`/health`、启动器），不会静默处理。
- **选项表只有简中**；其他语言退回 1 标记/通用切分，0 标记累计帧里的未知选项可能仍粘在正文后。
- **历史/回放**：backlog/save/load 帧丢弃且不写 `seen`，回滚后重放会重新发出；但本桥会话里**已经发过**的行在重放时仍会被全局 `seen` 压掉。
- 同一时间只跑一份桥；不要在 2333 上同时开 Luna。
- 仅 Windows（注入到 x64 进程的 Windows DLL）。

## 目录

```text
start_bridge.cmd / start_bridge.ps1   一键启动/重连桥（自动找 PID + 等健康）
fetch_textractor.ps1                  下载并校验 Textractor_260801.zip
textractor_ws_bridge.py               TextractorCLI <-> WebSocket 桥
origin_policy.py                      Origin 白名单（只用标准库，有单测）
inject_textractor.py                  LoadLibraryW 注入器
text_filter.py                        Artemis 线程过滤 / 选项切分
known_choices_cn.json                 17 组简中选项（见上）
test_text_filter.py                   29 个过滤器单测
test_origin_policy.py                 11 个 Origin 策略单测（不依赖 aiohttp）
ws_probe.py                           最小 WS 抓取客户端（日志按 5 MB 轮转）
requirements.txt                      aiohttp
LICENSE                               MIT
NOTICE                                第三方 / 游戏文本说明
.gitignore                            忽略 Textractor 二进制、日志、venv、临时目录
docs/FINDINGS.md                      排查记录、Luna 为何失败、上游链接
```

## 验证记录（2027-01-01，build 27669301）

```text
2027-01-01T10:30:26 CLI [...] Textractor: InsertArtemis64Hook failed
2027-01-01T10:30:26 CLI [...] vnreng: INSERT Artemis New Hook
2027-01-01T10:30:26 CLI [...] Textractor: inserting hook: Artemis
2027-01-01T10:30:26 CLI [...] vnreng:Artemis: pattern not found
2027-01-01T10:31:09 CLI [2:2F784:14015AFBA:1401A5771:0:Artemis:HS65001#-44@14015AFBA] 真琴「笨蛋，迟到没超过三分之一节课的时间还能算作迟到……再不去就要被算作旷课了。」
2027-01-01T10:31:09 TEXT HS65001#-44@14015AFBA 真琴「笨蛋，迟到没超过三分之一节课的时间还能算作迟到……再不去就要被算作旷课了。」
2027-01-01T10:31:33 TEXT HS65001#-44@14015AFBA 【选择】1. 但同时也是个极端的老好人。 2. 不过，这才是鸟谷嘛。
```

- 文本已到达 WebSocket 客户端，包括选项帧与选后正文。
- 桥从另一个目录重启、对同一游戏进程重新注入成功（`injector exit=0`、`pipe connected`）；重启后因游戏被关闭、未再推进，未能再抓一行做文本验证。
- **2027-01-01 12:16 — 加固版桥（`8d07ba9`）实机端到端通过**：`injector exit=0`、`clients=1`，同一会话收到 4 帧，含 `【选择】1. 我其实也挺感谢你的。 2. 要是现在不照办，谁知道你之后会怎么说我。` 及选后正文 `直哉「要是现在不照办，谁知道你之后会怎么说我。」`；只有缩进标记的历史帧被丢弃。实测校验：`GET /api/textinput` → 405；带 `Origin: https://evil.example` 或 `Origin: null` 的 `POST textinput`/`shutdown` → 403。
- **2027-01-01 — 复审后续**：WS 与 `/health` 现在和写接口一样拒绝不透明来源（`Origin: null`、空值、`file://`），沙箱化跨站 iframe 不能再订阅或读 `lastText`；`start_bridge.cmd` 传出启动器退出码；`known_choices_cn.json` 缺失或损坏时在桥日志、`/health` 和启动器里给出警告，不再静默退回；队列丢行改为聚合计数；`ws_probe.log` 按 5 MB 轮转；中文 `/health` 示例与英文对齐。启动器的 aiohttp 探测改为只用 `find_spec` 定位、不再真正 import，因为有些机器上 import aiohttp 会触发 WMI 挂起；桥和 `ws_probe.py` 在 import aiohttp 前先 patch `platform`。
- 本轮用单测 + aiohttp 测试服务器冒烟验证（未再开实机游戏会话）：WS/health 不带 `Origin`、回环、Tauri → 200/已连接；`Origin: null`、空值、`file://`、跨站 → 403；`GET /api/textinput` → 405；损坏的选项 JSON 在 `/health` 中可见；模拟 600 次队列丢行只写 3 条聚合 `QUEUE FULL` 日志；`ws_probe.py` 把 5 MB 日志轮转到 `.1`；桩启动脚本确认 `start_bridge.cmd` 原样返回 `start_bridge.ps1` 的 0/1/7，且 PowerShell 5.1 与 7.7 都能解析启动器。
- `python -m unittest -v test_text_filter test_origin_policy` → 29 个过滤器 + 11 个 Origin 单测 OK（共 40 个）。

更长的排查记录见 [docs/FINDINGS.md](docs/FINDINGS.md)。

## 致谢与许可

- [Chenx221/Textractor](https://github.com/Chenx221/Textractor)：带 `Artemis64` / `Artemis` / `ArtemisEx` x64 hook 的 fork，正是它让这个构建可 hook。GPL-3.0；**本仓库不包含**，由使用者自行从 release 下载。
- [Artikash/Textractor](https://github.com/Artikash/Textractor) 与 [Blu3train 的 PR #1182](https://github.com/Artikash/Textractor/pull/1182)：Artemis x64 hook 的早期工作。
- [LunaTranslator #2703](https://github.com/HIllya51/LunaTranslator/issues/2703)：描述该失败模式的 bug 报告。
- 本仓库的桥、启动器、过滤与文档：MIT，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

与 Makura、Steam、Textractor、LunaTranslator 无关联。仅供个人/本地化用途；仓库不包含游戏文件。
