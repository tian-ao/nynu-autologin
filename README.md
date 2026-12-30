# 南阳师范学院校园网自动登录（Windows）

开机连上 `NYNU-WLAN` 后自动完成网页认证，**无需打开浏览器**，掉线自动重连。仅使用 Python 标准库，零第三方依赖。

## 适用环境

- 学校：南阳师范学院，认证门户 `http://211.84.144.202`（锐捷 ePortal / SAM+）
- 系统：Windows 10 / 11
- 需要：Python 3（已安装 `py -3` 或 `python` 即可；若没装，也可把 `campus-autologin` 项目附带的 `python` 文件夹复制到本目录，安装器会自动识别）

## 使用方法

1. 把整个文件夹解压到一个**固定位置**（不要放桌面临时目录或 U 盘），路径中最好不含中文和空格。
2. 双击 `一键安装.bat`。
3. 按提示输入**学号**和**校园网密码**（即平时在认证网页输入的那组，注意大小写与全角/半角）。
4. 提示完成后重启电脑，或断开重连 `NYNU-WLAN` 测试；之后开机即自动联网，全程静默无弹窗。

> 如果 Windows Defender SmartScreen 拦截 `.bat`：选择「更多信息」→「仍要运行」。脚本不含任何第三方依赖，可自行查看源码。

## 命令行用法

```bat
python nynu_autologin.py --setup      重新配置账号密码
python nynu_autologin.py --install    安装开机自启
python nynu_autologin.py --uninstall  卸载开机自启
python nynu_autologin.py --check      查看当前联网状态
python nynu_autologin.py --logout     主动下线
python nynu_autologin.py --diagnose   诊断门户跳转与加密参数
python nynu_autologin.py --watch      常驻守护（开机自启默认使用）
```

运行日志写入同目录 `autologin.log`。

## 隐私与安全

- `config.json` 保存**明文账号密码**，首次配置后自动生成，**已加入 `.gitignore`**。
- 切勿把 `config.json`、`autologin.log`、`diag/` 发给别人或上传到公开仓库。
- 源码本身不含任何账号密码，凭据只从 `config.json` 或环境变量 `NYNU_USER` / `NYNU_PASS` 读取。
- 请仅用于自己的账号和自己的设备，遵守学校校园网管理规定。

## 原理简述

1. 访问 `connect.rom.miui.com/generate_204` 探测外网；未认证时会被重定向到校园网门户，从中提取带 `wlanuserip`、`mac` 等参数的 `queryString`。
2. 先访问 `index.jsp?<queryString>` 获取门户 Cookie 与动态 RSA 公钥。
3. 按门户原版 JS 逻辑，将 `密码 + ">" + queryString 中的 mac` 反转后做裸 RSA 加密，提交到 `InterFace.do?method=login`。
4. 再次探测外网确认登录成功；守护模式下每 30 秒检查一次，掉线自动重连。
