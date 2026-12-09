# 让 AI 帮你部署

这个项目天生适合交给 AI：**一个 Python 文件 + 四个安装脚本 + 明确的验证命令**。
你只要把仓库地址和几句要求发过去，大部分 AI 都能替你装好。

下面按"你用什么 AI"和"你是什么系统"给出了可以直接复制的提示词。

---

## 0. 先记住一条安全红线

> **永远不要把 OCI 私钥（`.pem`）、`notify.json`、`ssh_key` 粘贴到聊天窗口里。**

正确做法是：让 AI **在你自己的电脑/服务器上执行命令**，它去读文件，而不是你把文件内容发过去。
网页版 AI 不能执行命令时，只让它**生成步骤**，由你自己粘贴执行。

---

## 1. 通用提示词（任何能执行命令的 AI）

把下面这段整段复制给 AI，只改最后两行的环境信息：

```text
帮我部署这个开源项目：https://github.com/heely/oci-arm-hunter

背景：它用来抢 Oracle Cloud 的免费 ARM 实例（VM.Standard.A1.Flex），
每次运行只尝试一次，靠系统定时任务每 5 分钟跑一次。

我的环境：
- 操作系统：macOS 14 / Ubuntu 24.04 / 群晖 DSM / OpenWrt 24.10 / Windows 11（选一个）
- OCI API 配置：已经在 ~/.oci/config（如果没配，先指导我配置）
- Telegram：想用 / 不想用（选一个）

请按这个顺序做，每一步先解释再执行：
1. 检查环境：python3 --version、openssl version、git --version
2. 把仓库克隆到 ~/oci-arm-hunter（没有 git 就下载 zip），
   然后优先运行 `sh setup.sh`（Windows 用 `setup.ps1`）完成引导式安装
3. 运行 python3 oci_hunter.py --check，把输出原样给我看
4. 如果 --check 通过，执行对应平台的安装脚本（install/ 目录里）
5. 验证定时任务是否生效，并告诉我：
   - 日志在哪里看
   - 怎么暂停 / 怎么彻底卸载
6. 如果哪一步报错，先解释原因、给出修复方案，再问我是否继续；
   不要跳过错误，也不要编造输出。

注意：不要 pip install 任何东西；这个项目只依赖标准库和系统的 openssl。
```

---

## 2. 按 AI 工具区分的用法

### Claude（claude.ai 网页版 / Claude Code）

| 形态 | 怎么用 |
|---|---|
| **Claude Code**（命令行） | 直接粘贴上面那段，它能执行命令；首次运行会让你确认权限 |
| **网页版** | 不能执行命令。把上面提示词里的"执行"改成"给我完整命令"，然后逐条复制到终端 |

网页版可以额外让它：*"把每一步做成一个可以直接粘贴的代码块，并标注预期输出。"*

### Codex（OpenAI）

在项目工作区里直接说：

```text
从 https://github.com/heely/oci-arm-hunter 克隆到当前工作区，
阅读 README.md，按我系统的安装脚本部署，并运行 --check 验证。
我的系统是 <macOS/Linux/Windows>。
```

Codex 的优势是它会自己读文件、跑命令、看输出，适合"一条龙"。

### DeepSeek Harness（本项目对话所在的环境）

它同时有 shell、文件读写和浏览器，最省事，直接说：

```text
帮我把 https://github.com/heely/oci-arm-hunter 部署到这台机器上，
用 <macOS/Linux> 的安装脚本，装完验证并告诉我日志位置。
```

如果你已经在用本会话，可以直接说：
*"把 oracle-arm-hunter 项目按 install/macos.sh 装到这台机器并验证。"*

### 通义千问 / 豆包 / Kimi / 文心 等网页版

它们通常**不能执行命令**，正确的用法是让它们当"翻译官"：

```text
我要在一台 <macOS/Linux/OpenWrt> 上部署 https://github.com/heely/oci-arm-hunter 。
你不能执行命令，请：
1. 先读 README 和 docs/TROUBLESHOOTING.md
2. 给我一份分步骤的操作清单，每步一条可直接粘贴的命令
3. 每步标注"预期输出"和"常见报错"
4. 最后给一份验证清单
```

拿到清单后自己执行；遇到报错再贴回去让它分析。

### Cursor / Windsurf / 其他 IDE 里的 AI

它们能读写文件、跑终端，用法和 Claude Code 一样，把第 1 节的提示词贴进 Chat 即可。

---

## 3. 分场景提示词

### 场景 A：我完全不懂，让 AI 全权负责

```text
我不懂 Linux，请一步一步带我部署 https://github.com/heely/oci-arm-hunter 。
每执行一条命令前，先用一句人话解释它会做什么；
需要我操作的地方（比如在浏览器里点按钮）单独标出来。
出错时不要让我自己猜，直接告诉我该复制哪段输出给你。
```

### 场景 B：只想用 Telegram，不想弄别的

```text
部署 https://github.com/heely/oci-arm-hunter 到 <系统>。
我只要 Telegram 通知：
1. 指导我用 @BotFather 建 bot 并拿到 token
2. 帮我用 getUpdates 取 chat_id
3. 生成 notify.json 并 chmod 600
4. 跑 --test-notify 确认手机能收到
其他配置保持默认（2 OCPU / 12 GB）。
```

### 场景 C：部署在 NAS 或 OpenWrt（没有图形界面）

```text
把 https://github.com/heely/oci-arm-hunter 部署到 <群晖/OpenWrt>。
注意：
- OpenWrt 上没有 pip，项目用 openssl 签名，不需要安装任何 Python 包
- 如果没有 python3，先 opkg install python3（OpenWrt）或说明替代方案
- 安装脚本用 install/openwrt.sh（OpenWrt）或 install/linux.sh（群晖）
装完请确认 cron / systemd 已经生效，并给出查看日志的命令。
```

### 场景 D：它已经跑起来了，但没抢到 / 报错了

```text
我的 oci-arm-hunter 在跑，但出现了这个问题：
<粘贴日志，去掉敏感信息>

请对照仓库里的 docs/TROUBLESHOOTING.md 判断属于哪一类：
1. 缺货（out of capacity）—— 正常，继续等
2. 限流（429）—— 检查间隔
3. 认证（401）—— 检查 API 密钥
4. 网络 / 代理问题
然后给出下一步，不要直接改我的配置。
```

### 场景 E：让它帮我做代码审查 / 安全自查

```text
请审查 https://github.com/heely/oci-arm-hunter 是否存在：
1. 会把私钥、token 提交进仓库的风险
2. 命令注入或路径穿越
3. 定时任务权限过高
4. 失败重试会不会无限打接口
逐条给出证据（文件:行号）和修复建议。
```

---

## 4. 验收清单（让 AI 逐项确认，别只听它说"装好了"）

```text
请逐条执行并贴出真实输出，不要省略：
1. python3 --version
2. openssl version
3. python3 oci_hunter.py --check
4. 定时任务状态：
   - macOS:  launchctl print gui/$(id -u)/com.oci-arm-hunter | grep -E "state|run interval"
   - Linux:  systemctl list-timers | grep oci
   - OpenWrt: crontab -l | grep oci_hunter
   - Windows: schtasks /Query /TN oci-arm-hunter
5. 最近一次运行日志（tail 10 行）
6. git status（确认没有把 notify.json / ssh_key 提交）
```

---

## 5. AI 最容易犯的 5 个错（提前拦住它）

| 错误 | 正确做法 |
|---|---|
| `pip install oci` | **不需要**。本项目自己用 openssl 签名；OpenWrt 上装不上 |
| 用 `--loop 300` 常驻 | 用系统定时器；macOS 会把长驻进程挂起（App Nap） |
| 把 `notify.json`、`ssh_key` 加进 git | 它们在 `.gitignore` 里，让它 `git status` 自查 |
| 在 Windows 上要求 `bash` | Windows 用 `install/windows.ps1`，或让它装 Git Bash |
| 抢到一台后不管 | 脚本有 `result.json` 守卫，存在就不会再建；换配置前先删它 |

---

## 6. 英文提示词（给英文 AI 用）

```text
Deploy https://github.com/heely/oci-arm-hunter on this machine (<macOS/Linux/OpenWrt/Windows>).

It grabs an Oracle Cloud Ampere A1 free instance. One pass per run; a system
scheduler runs it every 5 minutes. OCI API key is already at ~/.oci/config
(help me create it if missing). I want Telegram notifications (or: no notifications).

Steps:
1. Check python3 --version, openssl version, git --version
2. Clone to ~/oci-arm-hunter
3. Run `python3 oci_hunter.py --check` and show the real output
4. Install the matching script from install/ (launchd / systemd / cron / Task Scheduler)
5. Verify the scheduler is active and tell me the log path and how to stop/remove it
6. Do not `pip install` anything. Explain before executing each command.
   If a step fails, stop and explain instead of guessing.
```

---

## 7. 一句话总结

> 对 AI 说清楚三件事：**仓库地址、你的系统、要不要 Telegram**；
> 再加一句 **"每步先解释再执行，报错不要跳过"**。
> 剩下的它都能自己搞定。
