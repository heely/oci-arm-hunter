# oci-arm-hunter

Grab an **Oracle Cloud Ampere A1 (ARM) free-tier instance** without babysitting the console.
Run one pass from cron / launchd / systemd / Task Scheduler, get a Telegram message when it lands,
and the SSH key is ready to go.

**Project page:** https://heely.github.io/oci-arm-hunter/

- **No third-party Python packages** — stdlib only. RSA signing uses `cryptography` when
  present, otherwise the system `openssl` binary (works on OpenWrt and minimal NAS images).
- **Single file** — `oci_hunter.py`, copy it anywhere.
- **Cross-platform** — macOS, Linux, NAS (Synology/QNAP/fnOS), OpenWrt, Windows, Docker.
- **Notifications** — Telegram, Bark, or any JSON webhook.
- **Rate-limit aware** — backs off on 429/401/5xx, persists state, sends an hourly digest.
- **One pass per run** — immune to macOS App Nap and launchd timer freezing.

> Built from a real hunting session; see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
> for the lessons (and the billing math).

![terminal demo](docs/screenshots/success-en.png)

> 💡 **Stuck on `out of capacity`?** Upgrade to Pay As You Go first — the Always Free
> allowance stays free, but the capacity pool is better.
> [Why and how →](docs/WHY-PAYG.md)

## 1. OCI API key (one-time, 5 minutes)

1. Sign in to the [Oracle Cloud Console](https://cloud.oracle.com)
2. Avatar (top right) → **My profile** → **API keys** → **Add API key**
3. Choose **Generate API key pair**, download the private key (`.pem`)
4. Copy the configuration preview:

```ini
[DEFAULT]
user=ocid1.user.oc1..xxxx
fingerprint=aa:bb:cc:...
tenancy=ocid1.tenancy.oc1..xxxx
region=ap-osaka-1
key_file=/path/to/your-key.pem
```

5. Save it as `~/.oci/config` (Windows: `C:\Users\<you>\.oci\config`) and fix `key_file`.

> Prefer to let an AI do it? See **[Deploy with AI](docs/AI-DEPLOY.md)** —
> ready-to-paste prompts for Claude, Codex, DeepSeek Harness, Qwen, Doubao and friends.

## 2. Notifications (optional, 1 minute)

```bash
cp notify.example.json notify.json
```

```json
{
  "type": "telegram",
  "bot_token": "123456:AAxxxx",
  "chat_id": "123456789"
}
```

Get the values:

1. Telegram → **@BotFather** → `/newbot` → copy the token
2. Open your new bot and send it any message
3. Visit `https://api.telegram.org/bot<token>/getUpdates` → `"chat":{"id":...}` is your `chat_id`

No `notify.json` means no notifications — everything else still works.

## 3. One-command setup (recommended)

```bash
git clone https://github.com/heely/oci-arm-hunter && cd oci-arm-hunter
sh setup.sh
```

Windows: run `.\setup.ps1` in PowerShell from the project folder.

The wizard checks Python, validates your OCI config, links Telegram, runs the
self-test and offers to install the scheduler.

### Manual

```bash
python3 oci_hunter.py --check      # credentials, region, image, subnet, spec
python3 oci_hunter.py --test-notify
python3 oci_hunter.py              # one attempt pass (what the scheduler runs)
```

`out of capacity` means everything is wired correctly — there is simply no host right now.

## 4. Schedule it

| Platform | Command | Scheduler |
|---|---|---|
| macOS | `bash install/macos.sh` | launchd, every 5 min |
| Linux / NAS | `sudo bash install/linux.sh` | systemd timer, every 5 min |
| OpenWrt | `sh install/openwrt.sh` | cron, every 5 min |
| Windows | `powershell -ExecutionPolicy Bypass -File install\windows.ps1` | Task Scheduler, every 5 min |
| Docker | see below | long-running container |

```bash
# Docker (NAS)
docker build -t oci-arm-hunter .
docker run -d --restart unless-stopped --name oci-hunter \
  -v ~/.oci:/root/.oci:ro \
  -v "$PWD/notify.json:/app/notify.json:ro" \
  oci-arm-hunter
```

Uninstall: `bash install/macos.sh --uninstall`, `sudo bash install/linux.sh --uninstall`,
`sh install/openwrt.sh --uninstall`, `schtasks /Delete /TN oci-arm-hunter /F`.

## 5. Options

```bash
python3 oci_hunter.py --ocpus 1 --memory 6        # smaller shape, easier to get
python3 oci_hunter.py --boot-gb 100               # 200 GB free block storage total
python3 oci_hunter.py --image-match 24.04         # pin an image version
python3 oci_hunter.py --subnet ocid1.subnet...    # pick a subnet explicitly
python3 oci_hunter.py --loop 300                  # long-running mode (not recommended)
```

On success the result lands in `result.json` (instance OCID, public IP, shape, image) and the
SSH key is generated at `./ssh_key`:

```bash
ssh -i ssh_key ubuntu@<public-ip>
```

## Screenshots

| | |
|---|---|
| ![check](docs/screenshots/check-en.png) | ![run](docs/screenshots/run-en.gif) |
| ![telegram](docs/screenshots/telegram-en.png) | |

## FAQ

**Stuck on `out of capacity`?**
Popular regions (Osaka, Tokyo, Seoul) are almost always dry. Keep running, or grab a
smaller shape (`--ocpus 1 --memory 6`) and resize later.

**`429 TooManyRequests`?**
The launch API is rate limited. The script pauses 30 minutes (2 hours after three hits).
Do not set the interval below ~5 minutes.

**Why not `--loop`?**
macOS suspends idle background processes (App Nap) and freezes launchd timers when the
display sleeps. One pass + a system scheduler is the reliable pattern — every installer
here does exactly that.

**Can I resize to 4C24G for free?**
Only if your tenancy has the old (pre-June-2026) allowance. The current documented
allowance is 1500 OCPU-hours + 9000 GB-hours/month ≈ **2C12G always-on**. More details in
[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Disclaimer

For personal/learning use only. Follow the
[Oracle Cloud Terms](https://www.oracle.com/legal/terms/): do not run multiple accounts to farm
free resources, do not resell free instances, do not hammer the API. You are responsible for
your own account and any charges.

## License

MIT — see [LICENSE](LICENSE).
