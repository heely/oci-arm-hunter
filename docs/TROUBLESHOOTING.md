# 踩坑与原理

这份文档记录我们实际抢机过程中遇到的问题，以及本项目为什么这样设计。
遇到问题时先看这里，大部分都能对上号。

---

## 1. 一直 `out of capacity`，但容量报告说 AVAILABLE

Oracle 有个容量预检接口（`CreateComputeCapacityReport`），它会返回：

```
AP-OSAKA-1-AD-1 -> AVAILABLE
```

但实际创建仍然返回：

```
500 InternalError: Out of host capacity.
```

**原因**：预检看的是"区域池子里有没有这种规格的空位"，而真正分配时还要通过
具体宿主机的准入控制，还要看镜像、启动盘、容错域。两者不是一回事。

**结论**：预检结果只能参考，**以实际创建结果为准**。本项目不做预检，直接尝试创建。

---

## 2. 429 TooManyRequests：请求太快会被限流

Oracle 对创建实例的接口有速率限制。我们实测：

- 间隔 60 秒，连续 3 次 → 触发 429
- 间隔 5 分钟（12 次/小时）→ 长期运行未见限流
- 间隔 15 分钟（4 次/小时）→ 非常安全

本项目的策略：

| 情况 | 行为 |
|---|---|
| 正常没货 | 保持节奏（建议 5 分钟） |
| 429 | 停 30 分钟；连续 3 次则停 2 小时 |
| 401 | 停 15 分钟（多半是密钥问题） |
| 5xx / 网络错误 | 停 5 分钟 |
| 其他 4xx | 直接退出，避免无效重试 |

**不要**把间隔调到 1 分钟以内，那是在拿账号冒险。

---

## 3. macOS：为什么是"一次运行 + 定时器"，而不是一个常驻循环

这是本项目最重要的设计决定。

我们最初写的是 `while True: 尝试; sleep(900)` 的常驻进程，结果：

- 长驻进程在后台被 macOS **App Nap** 挂起 → 十几个小时不动，日志一片空白
- 改用 launchd `StartInterval` 后，**显示器一关**，定时器又被系统"冻结"，连续 10 小时没触发
- 最后靠 `caffeinate -d -u -i -s` 常驻声明活跃，才彻底稳住

结论：

1. **每次运行几秒钟就退出**，系统没有任何机会挂起它
2. 调度交给系统定时器（launchd / systemd timer / cron / 计划任务）
3. 如果需要长时间无人值守，额外跑一个 `caffeinate -d -u -i -s`（macOS）

`install/macos.sh` 就是这样装的：launchd 每 5 分钟拉起一次，跑完立刻退出。

---

## 4. OpenWrt：为什么不装 OCI SDK

`pip install oci` 会拖进 `cryptography`，而它在 OpenWrt 的 musl/aarch64 上没有预编译轮子，
现场编译基本会失败（缺 rust、缺头文件）。

所以本项目的签名做了双路径：

```python
try:
    from cryptography...   # macOS / Windows / 常见 Linux 有轮子，直接用
except ImportError:
    subprocess.run(["openssl", "dgst", "-sha256", "-sign", key])  # OpenWrt 走这条
```

OpenWrt 只需要：

```sh
opkg update && opkg install python3
```

`openssl` 一般自带。这样在只有 512MB 内存的路由器上也能跑。

---

## 5. 免费额度到底是多少

Oracle 官方文档（2026 年）：

> All tenancies get the first **1,500 OCPU hours and 9,000 GB hours per month**
> for free for VM.Standard.A1.Flex.

换算成常驻规格：

| 规格 | 月消耗 | 是否免费 |
|---|---|---|
| 1 OCPU / 6 GB | 730 OCPU·h / 4380 GB·h | ✅ |
| **2 OCPU / 12 GB** | **1460 OCPU·h / 8760 GB·h** | ✅ 刚好卡满 |
| 4 OCPU / 24 GB | 2920 OCPU·h / 17520 GB·h | ❌ 超出部分计费 |

网友说的"抢到 2C12G 再升 4C24G 还免费"，多半是 2026 年 6 月前注册的老账号
（当时额度是 3000 OCPU·h / 18000 GB·h），新账号不要照抄。

A1 的参考单价：$0.01/OCPU·h、$0.0015/GB·h。多出来 2C12G 一个月约 **$27**。

**建议**：先抢 1C6G（`--ocpus 1 --memory 6`）更容易命中，抢到再原地扩容。

---

## 6. 升级 PAYG 之后

- 升级是**单向**的，不能退回纯免费账户
- 升级订单处理完后，容量预检会从 `OUT_OF_HOST_CAPACITY` 变成 `AVAILABLE`
  （我们实测时间点和 Oracle 订单邮件完全对得上）
- 但**这不等于立刻有机器**，热门区域该没货还是没货
- 免费额度内依然 $0，超出部分才计费；建议先在
  Billing → Budgets 设一个 $1 告警

---

## 7. 常见错误码对照

| 现象 | 原因 | 处理 |
|---|---|---|
| `Out of host capacity` | 区域没货 | 继续等，换小规格，或换区域 |
| `429 TooManyRequests` | 请求太快 | 拉长间隔，本项目自动退避 |
| `401 NotAuthenticated` | 密钥/fingerprint 不匹配 | 重新生成 API 密钥 |
| `404 NotFound` 且带 `opc-request-id` | 资源不属于该 compartment | 检查租户 OCID 是否填对 |
| `LimitExceeded` | 超出服务配额 | 检查是否已经有一台实例 |
| 连接超时 / 拒绝 | 本机网络或代理问题 | 先 `curl -I https://iaas.<region>.oraclecloud.com` |

---

## 8. 安全建议

- API 密钥等同于账号全部权限，**抢到机器后建议在控制台删掉这把密钥**
- `notify.json`、`ssh_key`、`*.pem` 都在 `.gitignore` 里，不要提交到公开仓库
- 不要用多个账号刷免费资源，Oracle 会合并/封禁
- 实例闲置（CPU/网络/内存 7 天低于 20%）可能被回收，记得跑点东西

---

## 9. 时间线（我们的真实经历，供参考）

| 时间 | 事件 |
|---|---|
| 第 1 天 | 控制台手动点，`Out of host capacity` |
| 第 1 晚 | 写脚本，60s 间隔 → 429，改为 15 分钟 |
| 第 2 天 | 长驻进程被 App Nap 挂起 23 小时 |
| 第 3 天 | 改 launchd StartInterval，显示器一关定时器冻结 10 小时 |
| 第 4 天 | 加 `caffeinate -d`，彻底稳定 |
| 第 5 天 | 升级 PAYG，预检变 AVAILABLE，但实际仍无货 |
| 持续 | 每 5 分钟一轮，等待放号 |
