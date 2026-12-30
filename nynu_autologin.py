#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""南阳师范学院校园网 (锐捷 ePortal / 211.84.144.202) 自动登录。

仅使用 Python 标准库，无需安装任何第三方包。
用法:
    python nynu_autologin.py --setup     交互式保存账号密码到 config.json
    python nynu_autologin.py             登录一次（已在线则直接退出）
    python nynu_autologin.py --watch     常驻守护，掉线自动重连
    python nynu_autologin.py --logout    主动下线
    python nynu_autologin.py --install   安装开机自启（静默后台运行）
    python nynu_autologin.py --uninstall 卸载开机自启
"""

import argparse
import getpass
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
LOG_FILE = BASE_DIR / "autologin.log"

PORTAL = "http://211.84.144.202"
LOGIN_API = PORTAL + "/eportal/InterFace.do?method=login"
LOGOUT_API = PORTAL + "/eportal/InterFace.do?method=logout"
PROBE_URL = "http://connect.rom.miui.com/generate_204"
FALLBACK_PROBE = "http://www.baidu.com"

# 锐捷 ePortal 前端 RSAUtils 使用的公钥（明文密码先反转再裸 RSA 加密）
PUBLIC_EXPONENT = "10001"
PUBLIC_MODULUS = (
    "94dd2a8675fb779e6b9f7103698634cd400f27a154afa67af6166a43fc2641722"
    "2a79506d34cacc7641946abda1785b7acf9910ad6a0978c91ec84d40b71d2891"
    "379af19ffb333e7517e390bd26ac312fe940c340466b4a5d4af1d65c3b594407"
    "8f96a1a51a5a53e4bc302818b7c9f63c4a1b07bd7d874cef1c3d4b2f5eb7871"
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)

# 强制直连并持久化 Cookie，避免 Clash / 系统代理劫持，且保留门户会话
COOKIE_JAR = http.cookiejar.CookieJar()
OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    urllib.request.HTTPCookieProcessor(COOKIE_JAR),
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


NO_REDIRECT_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    urllib.request.HTTPCookieProcessor(COOKIE_JAR),
    NoRedirect(),
)


def log(message):
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message)
    try:
        print(line)
    except UnicodeEncodeError:
        print(line.encode("gbk", errors="replace").decode("gbk"))
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def http_get(url, follow=False, timeout=8, referer=None):
    headers = {"User-Agent": USER_AGENT}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    opener = OPENER if follow else NO_REDIRECT_OPENER
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400 and not follow:
            return exc  # 302 的 Location 需要读取，不视为异常
        raise


def http_post(url, form, referer=None, timeout=10):
    data = urllib.parse.urlencode(form).encode("utf-8")
    return http_post_raw(url, data, referer=referer, timeout=timeout)


def http_post_raw(url, data, referer=None, timeout=10):
    """提交已按门户 JS 拼好的原始表单体，避免再次 urlencode。"""
    headers = {
        "User-Agent": USER_AGENT,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
    if referer:
        headers["Referer"] = referer
        headers["Origin"] = PORTAL
    if isinstance(data, str):
        data = data.encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    return OPENER.open(req, timeout=timeout)


def read_text(resp):
    raw = resp.read()
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def rsa_encrypt_password(password, exponent=PUBLIC_EXPONENT, modulus=PUBLIC_MODULUS):
    """精确复刻门户 RSAUtils.encryptedString 的 charCode 打包与裸 RSA 加密。"""
    e = int(exponent, 16)
    n = int(modulus, 16)
    chunk_size = 2 * (len(modulus) // 4 - 1)  # 2 * biHighIndex(modulus)
    codes = [ord(c) for c in password[::-1]]
    while len(codes) % chunk_size != 0:
        codes.append(0)
    blocks = []
    for start in range(0, len(codes), chunk_size):
        chunk = codes[start:start + chunk_size]
        m = 0
        for j in range(0, len(chunk), 2):
            word = chunk[j] + (chunk[j + 1] << 8)
            m += word << (16 * (j // 2))
        blocks.append(format(pow(m, e, n), "x"))
    return " ".join(blocks)


def fetch_portal_page(query_string):
    """像浏览器一样先打开门户页，获取 Cookie、动态公钥和隐藏字段。"""
    portal_url = PORTAL + "/eportal/index.jsp?" + query_string
    try:
        resp = http_get(portal_url, follow=True, timeout=10, referer=PORTAL)
        html = read_text(resp)
    except (urllib.error.URLError, OSError) as exc:
        log("打开门户页失败: %s" % exc)
        return portal_url, "", {}, PUBLIC_EXPONENT, PUBLIC_MODULUS, []

    hidden = {}
    for tag in re.findall(r"<input\b[^>]*>", html, flags=re.IGNORECASE):
        name = re.search(r'\bname=["\']([^"\']+)["\']', tag, flags=re.IGNORECASE)
        typ = re.search(r'\btype=["\']([^"\']+)["\']', tag, flags=re.IGNORECASE)
        value = re.search(r'\bvalue=["\']([^"\']*)["\']', tag, flags=re.IGNORECASE)
        if name and (not typ or typ.group(1).lower() == "hidden"):
            hidden[name.group(1)] = value.group(1) if value else ""

    exponent, modulus = PUBLIC_EXPONENT, PUBLIC_MODULUS
    pair = re.search(r'publicKey["\']?\s*[:=]\s*["\']([0-9a-fA-F]+)&([0-9a-fA-F]+)["\']', html)
    if pair:
        exponent, modulus = pair.group(1), pair.group(2)
    else:
        mod_match = re.search(r'publicKeyModulus\s*[:=]\s*["\']([0-9a-fA-F]{32,})["\']', html)
        exp_match = re.search(r'publicKeyExponent\s*[:=]\s*["\']([0-9a-fA-F]+)["\']', html)
        if mod_match:
            modulus = mod_match.group(1)
        if exp_match:
            exponent = exp_match.group(1)

    scripts = re.findall(r'<script\b[^>]*\bsrc=["\']([^"\']+)["\']', html, flags=re.IGNORECASE)
    return portal_url, html, hidden, exponent, modulus, scripts


def is_online():
    try:
        resp = http_get(PROBE_URL, follow=False)
        body = read_text(resp)
        if resp.status in (200, 204) and "211.84.144.202" not in body:
            return True
    except (urllib.error.URLError, OSError):
        pass
    return False


def get_query_string():
    """从未认证时的 302 / JS 跳转里拿到带 wlanuserip 等参数的 queryString。"""
    for url in (PROBE_URL, FALLBACK_PROBE):
        try:
            resp = http_get(url, follow=False)
            location = resp.headers.get("Location", "")
            body = read_text(resp)
            candidate = ""
            if "211.84.144.202" in location and "index.jsp" in location:
                candidate = urllib.parse.urlsplit(location).query
            elif "211.84.144.202" in body:
                m = re.search(r"eportal/index\.jsp\?([^'\"\s<>]+)", body)
                if m:
                    candidate = m.group(1)
            if candidate:
                return candidate
        except (urllib.error.URLError, OSError):
            continue
    return None


def diagnose():
    log("诊断: 当前在线 = %s" % is_online())
    query_string = get_query_string()
    if not query_string:
        log("诊断: 未捕获到门户跳转参数（可能已在线或未连 NYNU-WLAN）")
        return
    portal_url, html, hidden, exponent, modulus, scripts = fetch_portal_page(query_string)
    log("诊断: queryString = %s" % query_string[:160])
    log("诊断: 门户页 %d 字节, 脚本 = %s" % (len(html), scripts))
    log("诊断: 隐藏字段 = %s" % hidden)
    log("诊断: 公钥指数 = %s, 模数前 24 位 = %s..." % (exponent, modulus[:24]))
    log("诊断: Cookie = %s" % [c.name for c in COOKIE_JAR])


def double_encode(value):
    """复刻门户 login_bch.js 的 encodeURIComponent(encodeURIComponent(x))。"""
    return urllib.parse.quote(urllib.parse.quote(value, safe=""), safe="")


def do_login(username, password, verbose=False):
    query_string = get_query_string()
    if not query_string:
        if is_online():
            log("当前已经在线，无需登录")
            return True
        log("未获取到门户跳转参数，请确认已连接 NYNU-WLAN 且未开启代理")
        return False

    portal_url, html, hidden, exponent, modulus, scripts = fetch_portal_page(query_string)
    if verbose:
        log("诊断: 门户页 %d 字节, 脚本 = %s" % (len(html), scripts))
        log("诊断: 隐藏字段 = %s" % hidden)
        log("诊断: 公钥指数 = %s, 模数前 24 位 = %s..." % (exponent, modulus[:24]))
        log("诊断: Cookie = %s" % [c.name for c in COOKIE_JAR])

    # 关键：真实登录页会把「密码 + '>' + queryString 中的 mac」一起 RSA 加密
    params = urllib.parse.parse_qs(query_string, keep_blank_values=True)
    mac = params.get("mac", [""])[0] or "111111111"
    encrypted = rsa_encrypt_password(password + ">" + mac, exponent, modulus)
    body = (
        "userId=" + double_encode(username)
        + "&password=" + double_encode(encrypted)
        + "&service="
        + "&queryString=" + query_string
        + "&operatorPwd=&operatorUserId=&validcode="
        + "&passwordEncrypt=" + double_encode("true")
    )

    try:
        resp = http_post_raw(LOGIN_API, body, referer=portal_url)
        result = json.loads(read_text(resp).lstrip("\ufeff"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log("登录请求异常: %s" % exc)
        return False

    message = result.get("message", "")
    if result.get("result") == "success" or "成功" in message or "已在线" in message:
        time.sleep(1.5)
        if is_online():
            log("登录成功，网络已连通")
            return True
        log("门户返回成功但外网仍不通，可能需要先在门户页面点一次「下线」再重试")
        return False

    log("登录失败: %s | 服务端完整响应: %s" % (message or result, json.dumps(result, ensure_ascii=False)))
    return False


def do_logout():
    try:
        resp = http_get(PORTAL + "/eportal/redirectortosuccess.jsp", follow=False)
        location = resp.headers.get("Location", "")
        m = re.search(r"userIndex=([^&]+)", location)
        if not m:
            log("当前似乎不在线，无法获取会话信息")
            return False
        resp = http_post(LOGOUT_API, {"userIndex": m.group(1)}, referer=PORTAL)
        result = json.loads(read_text(resp).lstrip("\ufeff"))
        log("下线结果: %s" % result.get("message", result.get("result")))
        return result.get("result") == "success"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log("下线异常: %s" % exc)
        return False


def load_credentials():
    username = os.environ.get("NYNU_USER", "").strip()
    password = os.environ.get("NYNU_PASS", "").strip()
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
            username = username or str(cfg.get("username", "")).strip()
            password = password or str(cfg.get("password", "")).strip()
        except (OSError, ValueError) as exc:
            log("读取 config.json 失败: %s" % exc)
    return username, password


def setup():
    old_user, old_pass = load_credentials()
    username = input("学号 [%s]: " % old_user).strip() or old_user
    password = getpass.getpass("校园网密码（直接回车保留原密码）: ").rstrip("\r\n") or old_pass
    if not username or not password:
        log("账号或密码为空，未保存")
        return False
    CONFIG_FILE.write_text(
        json.dumps({"username": username, "password": password}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    log("已保存配置到 %s（请勿外发此文件）" % CONFIG_FILE)
    return True


def startup_vbs_path():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "NYNU_AutoLogin.vbs"


def install_autostart():
    vbs = startup_vbs_path()
    if not vbs:
        log("无法确定 Windows 启动目录")
        return False
    vbs.parent.mkdir(parents=True, exist_ok=True)
    cmd = '"%s" "%s" --watch' % (sys.executable, Path(__file__).resolve())
    escaped = cmd.replace('"', '""')
    vbs.write_text(
        'Set ws = CreateObject("WScript.Shell")\n'
        'ws.Run "%s", 0, False\n' % escaped,
        encoding="ascii",
    )
    log("已安装开机自启: %s" % vbs)
    return True


def uninstall_autostart():
    vbs = startup_vbs_path()
    if vbs and vbs.exists():
        vbs.unlink()
        log("已卸载开机自启")
    else:
        log("未找到开机自启项")


def watch(username, password):
    log("守护模式已启动，每 30 秒检查一次网络")
    failures = 0
    while True:
        try:
            if is_online():
                if failures:
                    log("网络已恢复")
                failures = 0
            else:
                log("检测到未认证，正在自动登录...")
                if do_login(username, password):
                    failures = 0
                else:
                    failures += 1
        except Exception as exc:  # 开机初期网络未就绪时不要崩掉
            log("检查异常: %s" % exc)
            failures += 1
        interval = 300 if failures >= 3 else 30
        if failures >= 3:
            log("连续失败，冷却 5 分钟后重试，避免触发验证码或锁号")
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="南阳师范学院校园网自动登录")
    parser.add_argument("--setup", action="store_true", help="交互式配置账号密码")
    parser.add_argument("--watch", action="store_true", help="常驻守护，掉线自动重连")
    parser.add_argument("--logout", action="store_true", help="下线")
    parser.add_argument("--install", action="store_true", help="安装开机自启")
    parser.add_argument("--uninstall", action="store_true", help="卸载开机自启")
    parser.add_argument("--check", action="store_true", help="只检查当前网络状态")
    parser.add_argument("--diagnose", action="store_true", help="诊断门户跳转与加密参数，不提交登录")
    args = parser.parse_args()

    if args.setup:
        setup()
        return
    if args.install:
        install_autostart()
        return
    if args.uninstall:
        uninstall_autostart()
        return
    if args.check:
        log("当前状态: %s" % ("在线" if is_online() else "未认证"))
        return
    if args.diagnose:
        diagnose()
        return
    if args.logout:
        do_logout()
        return

    username, password = load_credentials()
    if not username or not password:
        log("未找到账号密码，请先运行: python nynu_autologin.py --setup")
        return

    if args.watch:
        watch(username, password)
    else:
        if is_online():
            log("当前已经在线，无需登录")
        else:
            do_login(username, password)


if __name__ == "__main__":
    main()
