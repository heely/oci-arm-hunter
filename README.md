# oci-arm-hunter

[English](README.en.md) · 中文 · **项目主页** https://heely.github.io/oci-arm-hunter/

抢 Oracle Cloud **Ampere A1（ARM）免费实例**的小工具。一条命令跑一次，配合系统定时任务就是 7×24 自动抢机；抢到后 Telegram 通知，并自动退出。

- **零第三方依赖**：只用 Python 标准库；RSA 签名优先用 `cryptography`，没有就自动调用系统的 `openssl`
- **单文件**：`oci_hunter.py`，复制走就能跑
- **跨平台**：macOS / Linux / NAS（群晖、威联通、飞牛）/ OpenWrt / Windows
- **自带通知**：Telegram（也支持 Bark、通用 Webhook）
- **防风控**：429 自动退避、401 自动暂停、状态持久化、每小时汇报
- **一次运行 = 一次尝试**，所以不会被 macOS 的 App Nap / launchd 空闲策略冻结

> 本项目来自一次真实的抢机实践，`docs/TROUBLESHOOTING.md` 里记录了踩过的坑。

![demo](docs/screenshots/success.png)

> 💡 **一直卡在 `out of capacity`？** 先升级到 PAYG —— 免费额度不变，但容量池优先级更高。
> [为什么要在第一时间升级，以及怎么开通 →](docs/WHY-PAYG.md)

## 1. 准备 OCI API 密钥（一次性，5 分钟）

1. 登录 [Oracle Cloud 控制台](https://cloud.oracle.com)
2. 右上角头像 → **我的概要信息** → 左侧 **API 密钥** → **添加 API 密钥**
3. 选 **生成 API 密钥对**，下载私钥（`.pem`，不要改名）
4. 页面会给出配置预览，长这样：

```ini
[DEFAULT]
user=ocid1.user.oc1..xxxx
fingerprint=aa:bb:cc:...
tenancy=ocid1.tenancy.oc1..xxxx
region=ap-osaka-1
key_file=/path/to/your-key.pem
```

5. 把它保存到 `~/.oci/config`（Windows 是 `C:\Users\<你>\.oci\config`），并把 `key_file` 改成真实的私钥路径。

> 懒得自己动手？把仓库丢给 AI 就行：见 **[让 AI 帮你部署](docs/AI-DEPLOY.md)**
> （Claude / Codex / DeepSeek Harness / 通义千问 / 豆包 的现成提示词）。

## 2. 配置通知（可选，1 分钟）

复制 `notify.example.json` 为 `notify.json`，填入 Telegram 机器人信息：

```json
{
  "type": "telegram",
  "bot_token": "123456:AAxxxx",
  "chat_id": "123456789"
}
```

怎么拿这两个值：

1. Telegram 搜 **@BotFather** → `/newbot` → 得到一个 token
2. 打开你新建的 bot，随便发一句话
3. 浏览器访问 `https://api.telegram.org/bot<你的token>/getUpdates`，里面 `"chat":{"id":...}` 就是 `chat_id`

不发通知也可以，删掉 `notify.json` 即可。

## 3. 一键安装（推荐，约 1 分钟）

```bash
git clone https://github.com/heely/oci-arm-hunter && cd oci-arm-hunter
sh setup.sh
```

Windows：克隆后进入目录，在 PowerShell 里执行 `.\setup.ps1`。

向导会自动：检查 Python → 检查 OCI 配置 → 绑定 Telegram → 自检 → 询问是否安装定时任务。

### 手动安装

```bash
# 体检：确认密钥、镜像、子网、规格都对
python3 oci_hunter.py --check

# 发一条测试消息（配置了 notify.json 才有用）
python3 oci_hunter.py --test-notify

# 跑一次（定时任务就是这样调用的）
python3 oci_hunter.py
```

看到 `out of capacity` 就说明一切正常，只是没货——交给定时任务慢慢抢。

## 4. 设置成自动抢（各平台）

先 `cd` 到本项目目录，然后执行对应脚本：

| 平台 | 命令 | 调度方式 |
|---|---|---|
| macOS | `bash install/macos.sh` | launchd，每 5 分钟 |
| Linux / NAS | `sudo bash install/linux.sh` | systemd timer，每 5 分钟 |
| OpenWrt | `sh install/openwrt.sh` | cron，每 5 分钟 |
| Windows | `powershell -ExecutionPolicy Bypass -File install\windows.ps1` | 计划任务，每 5 分钟 |
| Docker（NAS） | 见下方 | 容器常驻 |

卸载：

```bash
bash install/macos.sh --uninstall      # macOS
sudo bash install/linux.sh --uninstall # Linux
sh install/openwrt.sh --uninstall      # OpenWrt
# Windows: schtasks /Delete /TN "oci-arm-hunter" /F
```

### Docker（群晖 / 威联通 / 飞牛等）

```bash
docker build -t oci-arm-hunter .
docker run -d --restart unless-stopped --name oci-hunter \
  -v ~/.oci:/root/.oci:ro \
  -v "$PWD/notify.json:/app/notify.json:ro" \
  oci-arm-hunter
```

容器里用 `--loop 300` 常驻（Linux 容器不会有 App Nap 问题）。

## 5. 常用参数

```bash
python3 oci_hunter.py --ocpus 1 --memory 6        # 先抢小规格
python3 oci_hunter.py --boot-gb 100               # 启动盘 100G（免费额度 200G）
python3 oci_hunter.py --subnet ocid1.subnet...    # 指定子网
python3 oci_hunter.py --image-match 24.04         # 指定镜像版本
python3 oci_hunter.py --config ~/.oci/config      # 指定 OCI 配置
python3 oci_hunter.py --loop 300                  # 常驻模式（不推荐，见 FAQ）
python3 oci_hunter.py --force                     # 忽略退避，立刻尝试
```

抢到之后，信息保存在 `result.json`（实例 OCID、公网 IP、规格、镜像），
SSH 私钥自动生成在 `ssh_key`：

```bash
ssh -i ssh_key ubuntu@<公网IP>
```

## 6. 常见问题

**Q: 一直 `out of capacity` 怎么办？**

热门区域（大阪、东京、首尔）几乎常年没货。坚持跑就对了；也可以先用 `--ocpus 1 --memory 6` 抢小规格，抢到后再扩。

**Q: 出现了 `throttled (429)`？**

Oracle 对创建接口有速率限制。脚本会自动停 30 分钟（连续三次则停 2 小时）。不要手动把间隔调到 1 分钟以内。

**Q: `401`？**

API 密钥不对（fingerprint 和私钥不匹配，或密钥被删）。脚本会停 15 分钟，改好后重跑即可。

**Q: 为什么不用 `--loop`？**

macOS 会在空闲时挂起长驻进程（App Nap），Windows 睡眠、Linux 挂起同理。
**一次运行 + 系统定时器**最稳，所有平台的安装脚本都是这么做的。

**Q: 抢到后想扩容到 4C24G？**

可以，但先看 `docs/TROUBLESHOOTING.md` 里的计费说明：Always Free 只覆盖 1500 OCPU 小时 + 9000 GB 小时/月，约等于 2C12G 常驻。

更多问题见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

## 7. 截图

| 体检 | 运行 |
|---|---|
| ![check](docs/screenshots/check.png) | ![run](docs/screenshots/run.gif) |

通知效果（示意图）：

![telegram](docs/screenshots/telegram.png)

## 8. 目录结构

```
oci-arm-hunter/
├── oci_hunter.py            主程序（单文件）
├── setup.sh                 macOS/Linux/OpenWrt 一键安装向导
├── setup.ps1                Windows 一键安装向导
├── notify.example.json      通知配置模板
├── config.example.ini       OCI 配置模板
├── install/
│   ├── macos.sh             launchd 安装脚本
│   ├── linux.sh             systemd 安装脚本
│   ├── openwrt.sh           cron 安装脚本
│   └── windows.ps1          计划任务安装脚本
├── docs/TROUBLESHOOTING.md  踩坑与原理
├── docs/AI-DEPLOY.md        让 AI 帮你部署的提示词
└── result.json / state.json / ssh_key   运行时生成（已 gitignore）
```

## 9. 免责声明

仅供学习与个人使用。请遵守 [Oracle 云服务条款](https://www.oracle.com/legal/terms/)：
不要用多个账号刷免费资源，不要转卖免费实例，不要高频请求接口。
因使用本工具导致的账号限制、费用等问题由使用者自行承担。

## License

MIT
