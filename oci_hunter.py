#!/usr/bin/env python3
"""
oci-arm-hunter — grab an Oracle Cloud Always Free / PAYG Ampere A1 instance.

Zero third-party Python dependencies:
  * if the `cryptography` package is available it is used for RSA signing
  * otherwise the script shells out to `openssl dgst -sha256 -sign`
    (works on OpenWrt / minimal NAS images)

Requires only: python3 + openssl + a valid ~/.oci/config.

Usage:
    python3 oci_hunter.py --check          # verify credentials, show plan
    python3 oci_hunter.py                  # one attempt pass (what cron runs)
    python3 oci_hunter.py --loop 300       # keep running, pass every 5 min
    python3 oci_hunter.py --test-notify    # send a test Telegram message

Exit codes: 0 = normal (even if out of capacity), 1 = configuration error.
"""
from __future__ import annotations

import argparse
import base64
import configparser
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
NOTIFY_FILE = os.path.join(HERE, "notify.json")

# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def log(msg: str) -> None:
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: str, data) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def load_state() -> dict:
    st = load_json(STATE_FILE, {})
    for k, v in (("attempts", 0), ("no_cap", 0), ("throttled", 0),
                 ("errors", 0), ("passes", 0), ("started", time.time()),
                 ("last_report", time.time()), ("after", 0)):
        st.setdefault(k, v)
    return st


# --------------------------------------------------------------------------
# OCI request signing
# --------------------------------------------------------------------------

try:  # optional fast path
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding as _padding

    _HAVE_CRYPTO = True
except Exception:  # pragma: no cover - minimal systems
    _HAVE_CRYPTO = False


class Signer:
    def __init__(self, key_path: str):
        self.key_path = os.path.expanduser(key_path)
        if not os.path.exists(self.key_path):
            die(f"API private key not found: {self.key_path}")
        self._key = None
        if _HAVE_CRYPTO:
            with open(self.key_path, "rb") as f:
                self._key = serialization.load_pem_private_key(f.read(), password=None)

    def sign(self, data: bytes) -> str:
        if self._key is not None:
            sig = self._key.sign(data, _padding.PKCS1v15(), hashes.SHA256())
            return base64.b64encode(sig).decode()
        # openssl fallback (OpenWrt, minimal NAS, any python without cryptography)
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp.write(data)
            path = tmp.name
        try:
            out = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", self.key_path, path],
                capture_output=True, check=True).stdout
        except FileNotFoundError:
            die("neither `cryptography` nor `openssl` is available for signing")
        except subprocess.CalledProcessError as exc:
            die("openssl signing failed: " + exc.stderr.decode(errors="replace")[:200])
        finally:
            os.unlink(path)
        return base64.b64encode(out).decode()


class OciError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message


class OciClient:
    def __init__(self, cfg_path: str):
        cp = configparser.ConfigParser()
        if not cp.read(os.path.expanduser(cfg_path)):
            die(f"cannot read OCI config: {cfg_path}  (see config.example.ini)")
        c = cp["DEFAULT"]
        for key in ("user", "fingerprint", "tenancy", "region", "key_file"):
            if not c.get(key):
                die(f"missing `{key}` in {cfg_path}")
        self.user = c["user"]
        self.tenancy = c["tenancy"]
        self.fingerprint = c["fingerprint"]
        self.region = c["region"]
        self.signer = Signer(c["key_file"])
        self.host = f"iaas.{self.region}.oraclecloud.com"
        self.host_identity = f"identity.{self.region}.oraclecloud.com"

    # -- transport ---------------------------------------------------------
    def request(self, method: str, path: str, query: str = "", body=None,
                host: str = None):
        host = host or self.host
        date = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        target = method.lower() + " " + path + (f"?{query}" if query else "")

        headers = {"date": date, "host": host}
        payload = b""
        if body is not None:
            payload = json.dumps(body).encode()
            headers["content-type"] = "application/json"
            headers["content-length"] = str(len(payload))
            headers["x-content-sha256"] = base64.b64encode(
                hashlib.sha256(payload).digest()).decode()

        signed = ["date", "(request-target)", "host"]
        lines = [f"date: {date}", f"(request-target): {target}", f"host: {host}"]
        for extra in ("content-type", "content-length", "x-content-sha256"):
            if extra in headers:
                signed.append(extra)
                lines.append(f"{extra}: {headers[extra]}")

        signature = self.signer.sign("\n".join(lines).encode())
        key_id = f"{self.tenancy}/{self.user}/{self.fingerprint}"
        auth = (f'Signature version="1",keyId="{key_id}",algorithm="rsa-sha256",'
                f'headers="{" ".join(signed)}",signature="{signature}"')

        url = f"https://{host}{path}" + (f"?{query}" if query else "")
        req = urllib.request.Request(
            url, data=payload if body is not None else None, method=method.upper())
        req.add_header("Authorization", auth)
        for k, v in headers.items():
            if k != "host":
                req.add_header(k, v)

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw.decode()) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode(errors="replace")
            try:
                data = json.loads(raw)
                raise OciError(exc.code, data.get("code", ""),
                               data.get("message", raw[:200]))
            except json.JSONDecodeError:
                raise OciError(exc.code, "", raw[:200])
        except urllib.error.URLError as exc:
            raise OciError(0, "NetworkError", str(exc.reason))
        except TimeoutError:
            raise OciError(0, "Timeout", "request timed out")

    # -- resources ---------------------------------------------------------
    def availability_domains(self):
        data = self.request("GET", "/20160918/availabilityDomains",
                            urllib.parse.urlencode({"compartmentId": self.tenancy}),
                            host=self.host_identity)
        return [d["name"] for d in data]

    def images(self, shape="VM.Standard.A1.Flex",
               operating_system="Canonical Ubuntu"):
        q = urllib.parse.urlencode({
            "compartmentId": self.tenancy, "shape": shape,
            "operatingSystem": operating_system,
            "sortBy": "TIMECREATED", "sortOrder": "DESC"})
        return self.request("GET", "/20160918/images", q)

    def subnets(self):
        q = urllib.parse.urlencode({"compartmentId": self.tenancy})
        return self.request("GET", "/20160918/subnets", q)

    def launch(self, ad: str, shape: str, ocpus: float, memory: float,
               image_id: str, subnet_id: str, ssh_key: str, name: str,
               boot_gb: int = 50, fault_domain: str = None):
        body = {
            "compartmentId": self.tenancy,
            "availabilityDomain": ad,
            "displayName": name,
            "shape": shape,
            "shapeConfig": {"ocpus": ocpus, "memoryInGBs": memory},
            "sourceDetails": {"sourceType": "image", "imageId": image_id,
                              "bootVolumeSizeInGBs": boot_gb},
            "createVnicDetails": {"subnetId": subnet_id, "assignPublicIp": True},
            "metadata": {"ssh_authorized_keys": ssh_key},
        }
        if fault_domain:
            body["faultDomain"] = fault_domain
        return self.request("POST", "/20160918/instances", body=body)

    def instance(self, instance_id: str):
        return self.request("GET", f"/20160918/instances/{instance_id}")

    def public_ip(self, instance_id: str):
        q = urllib.parse.urlencode({"compartmentId": self.tenancy,
                                    "instanceId": instance_id})
        for att in self.request("GET", "/20160918/vnicAttachments", q):
            vnic = self.request("GET", f"/20160918/vnics/{att['vnicId']}")
            if vnic.get("publicIp"):
                return vnic["publicIp"]
        return None


def die(msg: str):
    log("FATAL: " + msg)
    sys.exit(1)


# --------------------------------------------------------------------------
# notifications
# --------------------------------------------------------------------------


class Notifier:
    def __init__(self):
        self.conf = load_json(NOTIFY_FILE, None)
        self.enabled = bool(self.conf)

    def _raw_send(self, title: str, body: str) -> None:
        kind = self.conf.get("type", "telegram")
        if kind == "telegram":
            token = self.conf["bot_token"]
            payload = urllib.parse.urlencode({
                "chat_id": str(self.conf["chat_id"]),
                "text": f"{title}\n{body}",
                "disable_web_page_preview": "true"}).encode()
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            with urllib.request.urlopen(url, data=payload, timeout=20) as r:
                r.read()
        elif kind == "bark":
            url = "https://api.day.app/%s/%s/%s" % (
                self.conf["key"], urllib.parse.quote(title), urllib.parse.quote(body))
            urllib.request.urlopen(url, timeout=20).read()
        elif kind == "webhook":
            payload = json.dumps({"title": title, "body": body}).encode()
            req = urllib.request.Request(
                self.conf["url"], data=payload,
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=20).read()
        else:
            raise RuntimeError(f"unknown notify type: {kind}")

    def send(self, title: str, body: str) -> None:
        if not self.enabled:
            return
        try:
            kind = self.conf.get("type", "telegram")
            if kind == "telegram":
                token = self.conf["bot_token"]
                payload = urllib.parse.urlencode({
                    "chat_id": str(self.conf["chat_id"]),
                    "text": f"{title}\n{body}",
                    "disable_web_page_preview": "true"}).encode()
                url = f"https://api.telegram.org/bot{token}/sendMessage"
                with urllib.request.urlopen(url, data=payload, timeout=20) as r:
                    r.read()
            elif kind == "bark":
                url = "https://api.day.app/%s/%s/%s" % (
                    self.conf["key"],
                    urllib.parse.quote(title), urllib.parse.quote(body))
                urllib.request.urlopen(url, timeout=20).read()
            elif kind == "webhook":
                payload = json.dumps({"title": title, "body": body}).encode()
                req = urllib.request.Request(
                    self.conf["url"], data=payload,
                    headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=20).read()
            else:
                log(f"unknown notify type: {kind}")
                return
            log("notification sent")
        except Exception as exc:  # never let a notification break the hunt
            for attempt in range(2):
                try:
                    time.sleep(2)
                    self._raw_send(title, body)
                    log("notification sent (retry)")
                    return
                except Exception:
                    pass
            log(f"notification failed: {exc}")


# --------------------------------------------------------------------------
# main flow
# --------------------------------------------------------------------------


def pick_image(client: OciClient, prefer: str) -> dict:
    images = client.images()
    if not images:
        die("no Ubuntu image available for VM.Standard.A1.Flex")

    def key(img):
        name = img["displayName"]
        m = re.search(r"Ubuntu-(\d+)\.(\d+)", name)
        ver = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        minimal = 1 if "Minimal" in name else 0
        wanted = 1 if (prefer and prefer in name) else 0
        return (wanted, ver, -minimal, img.get("timeCreated", ""))

    return max(images, key=key)


def pick_subnet(client: OciClient, subnet_id: str | None) -> dict:
    subnets = client.subnets()
    if subnet_id:
        for s in subnets:
            if s["id"] == subnet_id:
                return s
        die(f"subnet not found: {subnet_id}")
    public = [s for s in subnets if not s.get("prohibitPublicIpOnVnic")]
    if not public:
        die("no public subnet found — create a VCN first "
            "(Networking → Virtual Cloud Networks → Start VCN Wizard)")
    return public[0]


def ensure_ssh_key(path: str) -> str:
    """Read the public key, generating a fresh ed25519 pair on first run."""
    path = os.path.expanduser(path)
    if not os.path.exists(path):
        priv = path[:-4] if path.endswith(".pub") else path + ".key"
        try:
            subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C",
                            "oci-arm-hunter", "-f", priv],
                           check=True, capture_output=True)
            log(f"generated ssh key: {priv}")
        except Exception as exc:
            die(f"no ssh key at {path} and ssh-keygen failed: {exc}")
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def hourly(st: dict, notifier: Notifier, spec: str, image: str) -> None:
    mins = int((time.time() - st["started"]) // 60)
    body = (f"运行 {mins // 60}h{mins % 60:02d}m · 轮次 {st['passes']}\n"
            f"规格 {spec} · 镜像 {image}\n"
            f"尝试 {st['attempts']} 次：没货 {st['no_cap']}，"
            f"限流 {st['throttled']}，错误 {st['errors']}\n"
            "状态：等待容量")
    log("HOURLY " + body.replace("\n", " | "))
    notifier.send("Oracle ARM 小时报", body)


def run_pass(client: OciClient, args, st: dict, notifier: Notifier) -> int:
    result_file = os.path.join(HERE, "result.json")
    if os.path.exists(result_file) and not args.force:
        log("result.json already exists — an instance was already created, "
            "exit (use --force to hunt another one)")
        return 0
    if not args.force and time.time() < st["after"]:
        log(f"back-off until {datetime.fromtimestamp(st['after']):%H:%M}, skip")
        return 0

    try:
        ads = client.availability_domains()
        image = pick_image(client, args.image_match)
        subnet = pick_subnet(client, args.subnet)
    except OciError as exc:
        st["errors"] += 1
        st["after"] = time.time() + 300
        save_json(STATE_FILE, st)
        log(f"setup failed: {exc} — pause 5 min")
        # keep the hourly cadence alive even while the network is down
        if time.time() - st["last_report"] >= 3600:
            notifier.send("Oracle ARM 网络异常",
                          f"{datetime.now():%H:%M} 起连续请求失败：\n{exc}\n"
                          "已自动暂停 5 分钟重试，无需手动处理。")
            st["last_report"] = time.time()
            save_json(STATE_FILE, st)
        return 0
    ssh_key = ensure_ssh_key(args.ssh_key_file)

    spec = f"{args.ocpus:g}C{args.memory:g}G"
    if st.get("image") != image["displayName"]:
        log(f"image: {image['displayName']}")
        st["image"] = image["displayName"]
    st["spec"] = spec
    save_json(STATE_FILE, st)

    for ad in ads:
        st["attempts"] += 1
        try:
            inst = client.launch(ad, args.shape, args.ocpus, args.memory,
                                 image["id"], subnet["id"], ssh_key, args.name,
                                 args.boot_gb)
            log(f"SUCCESS {ad} id={inst['id']}")
            ip = None
            for _ in range(10):
                time.sleep(5)
                ip = client.public_ip(inst["id"])
                if ip:
                    break
            result = {"instance": inst["id"], "name": inst.get("displayName"),
                      "ad": ad, "public_ip": ip, "spec": spec,
                      "image": image["displayName"],
                      "created": datetime.now().isoformat(timespec="seconds")}
            save_json(os.path.join(HERE, "result.json"), result)
            notifier.send("Oracle ARM 抢到了 🎉",
                          f"规格 {spec}\nIP {ip}\nAD {ad}\n实例 {inst['id']}")
            log(f"public ip: {ip}")
            return 0

        except OciError as exc:
            msg = exc.message.lower()
            if "out of host capacity" in msg or exc.code == "OutOfHostCapacity":
                st["no_cap"] += 1
                log(f"  {ad}: out of capacity（该可用域暂时没货，继续等待）")
            elif exc.status == 429 or exc.code == "TooManyRequests":
                st["throttled"] += 1
                wait = 1800 if st["throttled"] < 3 else 7200
                st["after"] = time.time() + wait
                save_json(STATE_FILE, st)
                log(f"  {ad}: throttled (429) — pause {wait // 60} min")
                return 0
            elif exc.status == 401:
                st["errors"] += 1
                st["after"] = time.time() + 900
                save_json(STATE_FILE, st)
                log(f"  {ad}: 401 — pause 15 min (check the API key)")
                return 0
            elif exc.status == 0 or (exc.status and exc.status >= 500):
                st["errors"] += 1
                st["after"] = time.time() + 300
                save_json(STATE_FILE, st)
                log(f"  {ad}: {exc} — pause 5 min")
                return 0
            else:
                die(f"unexpected API error: {exc}")
        except KeyboardInterrupt:
            return 0

    st["passes"] += 1
    if time.time() - st["last_report"] >= 3600:
        hourly(st, notifier, spec, image["displayName"])
        st["last_report"] = time.time()
    save_json(STATE_FILE, st)
    log(f"pass {st['passes']} done")
    return 0


def scheduler_status() -> str:
    """Best-effort detection of the installed scheduler entry."""
    import platform
    system = platform.system()
    if system == "Darwin":
        out = subprocess.run(["launchctl", "print",
                              f"gui/{os.getuid()}/com.oci-arm-hunter"],
                             capture_output=True, text=True)
        return "launchd 已安装" if out.returncode == 0 else "未安装（launchd 无记录）"
    if system == "Windows":
        out = subprocess.run(["schtasks", "/Query", "/TN", "oci-arm-hunter"],
                             capture_output=True, text=True)
        return "计划任务已安装" if out.returncode == 0 else "未安装"
    # Linux / OpenWrt
    out = subprocess.run(["systemctl", "list-timers", "--all"],
                         capture_output=True, text=True)
    if out.returncode == 0 and "oci-arm-hunter" in out.stdout:
        return "systemd timer 已安装"
    try:
        with open("/etc/crontabs/root", encoding="utf-8") as f:
            if "oci_hunter.py" in f.read():
                return "cron 已安装"
    except OSError:
        pass
    return "未安装（用 install/ 里的脚本安装）"


def cmd_doctor(client: OciClient, args, notifier: Notifier) -> int:
    print("\n环境自检 / doctor")
    print("-" * 46)
    ok = True

    def check(label, fn):
        nonlocal ok
        try:
            value = fn()
            print(f"  ✅ {label:<12} {value}")
        except Exception as exc:
            ok = False
            print(f"  ❌ {label:<12} {exc}")

    check("Python", lambda: sys.version.split()[0])
    check("签名方式", lambda: "cryptography 包" if _HAVE_CRYPTO else "openssl 命令行")
    check("OCI 配置", lambda: f"{client.region} · {client.tenancy[:22]}…")
    check("API 连通", lambda: ", ".join(client.availability_domains()))
    check("镜像", lambda: pick_image(client, args.image_match)["displayName"])
    check("公共子网", lambda: str(pick_subnet(client, args.subnet).get("displayName")))
    check("Telegram", lambda: "已配置" if notifier.enabled else "未配置（可选，不影响抢机）")
    check("定时任务", scheduler_status)
    check("已建实例", lambda: "有 result.json，已停止抢机"
          if os.path.exists(os.path.join(HERE, "result.json")) else "尚无")

    print("-" * 46)
    print("结果：" + ("全部正常 ✅" if ok else "有项目需要处理 ❌（看上面标红的行）"))
    return 0 if ok else 1


def cmd_check(client: OciClient, args) -> int:
    try:
        ads = client.availability_domains()
        image = pick_image(client, args.image_match)
        subnet = pick_subnet(client, args.subnet)
    except OciError as exc:
        st["errors"] += 1
        st["after"] = time.time() + 300
        save_json(STATE_FILE, st)
        log(f"setup failed: {exc} — pause 5 min")
        # keep the hourly cadence alive even while the network is down
        if time.time() - st["last_report"] >= 3600:
            notifier.send("Oracle ARM 网络异常",
                          f"{datetime.now():%H:%M} 起连续请求失败：\n{exc}\n"
                          "已自动暂停 5 分钟重试，无需手动处理。")
            st["last_report"] = time.time()
            save_json(STATE_FILE, st)
        return 0
    print(f"region      : {client.region}")
    print(f"availability: {', '.join(ads)}")
    print(f"image       : {image['displayName']}")
    print(f"subnet      : {subnet.get('displayName')} ({subnet['id']})")
    print(f"spec        : {args.ocpus:g} OCPU / {args.memory:g} GB "
          f"({args.shape})")
    print(f"ssh key     : {args.ssh_key_file or '(none)'}")
    print(f"notify      : {'on' if os.path.exists(NOTIFY_FILE) else 'off'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Grab an Oracle Cloud Ampere A1 instance (Always Free).")
    ap.add_argument("--config", default=os.environ.get(
        "OCI_CONFIG_FILE", os.path.expanduser("~/.oci/config")))
    ap.add_argument("--ocpus", type=float, default=2)
    ap.add_argument("--memory", type=float, default=12)
    ap.add_argument("--shape", default="VM.Standard.A1.Flex")
    ap.add_argument("--boot-gb", type=int, default=50)
    ap.add_argument("--image-match", default="",
                    help="prefer image names containing this string")
    ap.add_argument("--subnet", default=None, help="subnet OCID (optional)")
    ap.add_argument("--ssh-key-file",
                    default=os.path.join(HERE, "ssh_key.pub"),
                    help="public key injected into the instance "
                         "(auto-generated on first run)")
    ap.add_argument("--name", default="oracle-arm")
    ap.add_argument("--loop", type=int, default=0,
                    help="run continuously, sleep N seconds between passes")
    ap.add_argument("--force", action="store_true", help="ignore back-off")
    ap.add_argument("--check", action="store_true", help="print plan and exit")
    ap.add_argument("--doctor", action="store_true", help="run self-diagnostics")
    ap.add_argument("--test-notify", action="store_true")
    args = ap.parse_args()

    notifier = Notifier()
    if args.test_notify:
        notifier.send("oci-arm-hunter", "测试消息：通知通道已打通 ✅")
        return 0

    client = OciClient(args.config)
    if args.check:
        return cmd_check(client, args)
    if args.doctor:
        return cmd_doctor(client, args, notifier)

    st = load_state()
    if not os.path.exists(STATE_FILE):
        save_json(STATE_FILE, st)
        notifier.send("oci-arm-hunter 已启动",
                      f"{args.ocpus:g}C{args.memory:g}G · {client.region}")

    while True:
        try:
            run_pass(client, args, st, notifier)
        except OciError as exc:
            log(f"network/API error: {exc} — pause 5 min")
            time.sleep(300)
        if not args.loop:
            return 0
        time.sleep(args.loop)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
