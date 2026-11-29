<p align="center">
	<img src="pictures/Wi-PWN.png" width="110">
	<h3 align="center">Wi-PWN 2026 · reBLACK</h3>
	<p align="center">
	ESP8266 Wi-Fi 审计固件 + 网页控制台，中文 / English 双语界面<br>
	由 <b>Sam Denty</b> 设计，由 <b>真のBLACK</b> 修补
	</p>
</p>

<p align="center">
	<a href="https://github.com/DXHM/WiFi-PWN_reBLACK">GitHub</a> |
	<a href="firmware/刷机说明.md">刷机说明</a> |
	<a href="#编译">自行编译</a> |
	<a href="#faq">常见问题</a>
</p>

---

## 这是什么

Wi-PWN 是一个跑在 ESP8266 上的 Wi-Fi 测试固件，板子自己开热点，你用手机或电脑连上去就能通过网页界面做 AP 扫描、客户端扫描、Deauth 攻击、Beacon 洪水、解除认证检测这些操作，不需要装 App、不需要连外网。

这个仓库是 Sam Denty 原版 Wi-PWN 的 **reBLACK** 分支：

- 网页界面做了完整中文化（简体为主，英文界面保留，可随时切换）
- 修了一批原版遗留的逻辑 bug 和网页 bug
- 删掉了原版网页里内置的远程统计与远程代码执行通道
- 固件可直接刷写（`firmware/Wi-PWN-zh-4M.bin`，NodeMCU 4MB）

> ⚠️ 仅用于**你自己拥有或已获得书面授权**的网络做安全测试。干扰他人网络在绝大多数国家是违法的。

## 功能

| 模块 | 说明 |
|---|---|
| 扫描 | 周边 AP 列表（信道 / RSSI / 加密方式 / 是否隐藏 / 厂商） |
| 客户端 | 扫描已连到某个 AP 的客户端，含厂商与信号 |
| 攻击 | Deauth（单播/广播、原因码、发包速率、超时）、Beacon 洪水（随机 SSID/MAC、1 秒间隔）、Probe-Request 洪水 |
| 检测 | 解除认证检测（指定信道或全信道轮询、GPIO 报警） |
| 控制 | 6 个 GPIO 高低电平控制，可自定义引脚名 |
| 设置 | 界面语言、夜间模式、缓存、LED、隐藏 SSID、上游 Wi-Fi 等 |

界面中英双语，语言存 EEPROM（`0=English, 1=简体中文`），默认简体中文，切换后自动刷新。

## 快速开始

**方式一：直接刷现成固件（推荐）**

```powershell
pip install esptool
python -m esptool --port COM3 erase_flash
python -m esptool --port COM3 --baud 115200 write_flash `
  --flash_mode dio --flash_size 4MB --flash_freq 40m `
  0x00000 "firmware/Wi-PWN-zh-4M.bin"
```

- 镜像：`firmware/Wi-PWN-zh-4M.bin`（621 KB，含 bootloader，**必须从 0x00000 写**）
- SHA256：`0884AAA2A28F20686DF4B080F618DF6F6575353A39BEA2FA439A617E79848BEB`
- 下载模式：按住 `FLASH`(GPIO0) → 按一下 `RST` → 松开 `RST` → 松开 `FLASH`
- 也可以使用仓库里的 `ESP8266Flasher.exe`（offset `0x00000`、`4MB`、`DIO`、`40MHz`）

刷完上电，板子会开一个**开放热点 `Wi-PWN`**（无密码），连上后浏览器打开 `http://192.168.4.1` 走首次配置。忘记密码：把 `D2`(GPIO4) 短接到 GND 再上电，会恢复出厂并自动重启。

**方式二：自己编译** → 见下方[编译](#编译)。

## 硬件

| 板型 | 支持情况 |
|---|---|
| NodeMCU / ESP-12E（4 MB Flash） | ✅ 官方支持，即本仓库固件默认目标（4M1M：1 MB SPIFFS） |
| ESP-01 / ESP-01S（1 MB Flash） | ⚠️ 需要裁剪 `data.h` 里的厂商表，否则放不下 |
| 其它 ESP8266 | 理论可用，自行调整 Flash Size / SPI Mode |

USB 转串口芯片：CP210x 和 CH34x 驱动都在 `drivers/` 下。

## <a name="faq"></a>两个 Wi-Fi 模式的区别（Wi-Fi 服务器 / Wi-Fi 客户端）

设置页里的这两块是**两件不同的事**，可以同时开启：

| | Wi-Fi 服务器（AP / softAP） | Wi-Fi 客户端（STA） |
|---|---|---|
| 谁开热点 | **板子自己开**，你就是连上去的客户端 | **不**开热点，板子去连你家路由器的 Wi-Fi |
| 访问地址 | 固定 `http://192.168.4.1` | 路由器分配的 IP，或 `http://<ESP主机名>/` |
| 需要外部路由器 | 不需要，独立工作 | 需要 |
| 可配置项 | 热点名、密码、信道、是否隐藏 SSID | 上游 SSID、密码、ESP 主机名 |
| 典型用途 | 现场测试、随手掏出来就用 | 把板子挂在你自己的内网里，笔记本同网段直接访问，不用每次切 Wi-Fi |

要点：**开启“Wi-Fi 客户端”并不会关掉热点**，固件用的是 AP+STA 模式，两个同时存在。所以“客户端”那块不是给你连的 AP，而是让**板子作为一个客户端设备**加入你已有的网络。

代价：ESP8266 只有一个射频，AP+STA 时热点会被 STA 的信道绑住。上游路由器连不上或信道不同，热点就跟着抖。本版已做两件事缓解：STA 等待缩短到 10 秒，失败后把热点信道还原成设置里的值。

## 相对原版的改动

**安全**

- 删除 `_layouts/html.html` 中的远程统计（`analytics.samdd.me`）、聊天挂件，以及最严重的 `wss://injectify.samdd.me` + `eval()` 远程执行通道
- 信息页“检查更新”不再把设备 IP、芯片 ID、内存等拼进 URL 发给第三方站点

**固件逻辑**

- 设置读取时字符串未清空导致的累加
- `setLedPin()` 判断条件写反
- Beacon 间隔延迟一帧生效
- `saveSettings()` 重复解析块 + 回包顺序
- 两处 `c_str()` 悬空指针
- 嗅探帧短包越界
- 302 重定向缺 `Location`
- AP 扫描失败时前端永久卡死
- `goto` 跳入作用域
- 检测信道不读设置
- GPIO4 复位后不重启
- 热点 BSSID 每次开机都变 → 改为按芯片 ID 派生固定 MAC（修“密码正确却提示密码错误、要试两三次”）
- softAP 改用 WPA/WPA2 混合认证，密码不足 8 位时安全退化为开放网络
- STA 连接失败后还原热点信道

**网页**

- 设置/配置页 URL 参数未编码（SSID、密码含 `&` `+` `#` 会保存失败）
- `timeout` 设置在 `send()` 之后不生效
- 18 处复选框 label 未闭合、按钮标签错配、`for` 属性指错
- 缺 `DOCTYPE` / `lang`，中文页按英文渲染

**多语言与品牌**

- 中英双语页面与脚本全部编进固件，语言运行时可切换
- 攻击名 / 状态在协议层保持英文，仅显示层翻译，不影响判断逻辑
- 界面品牌统一为 Wi-PWN 2026，署名与链接更新到本仓库

## <a name="编译"></a>自行编译

需要：

- `arduino-cli`（测试于 1.6.x）
- ESP8266 core **2.0.0**（必须，新版 SDK 移除了 `wifi_send_pkt_freedom`）
- `ctags`（旧核心编译时会被调用）
- 工具链目录**不能带空格**（GCC 4.8 的 `CreateProcess` 会失败）

```powershell
# 1) 渲染网页（英文 + 简体中文）并写回 arduino/Wi-PWN/data.h
python tools\web_build\build_web.py

# 2) 编译，输出 firmware\Wi-PWN-zh-4M.bin
python tools\build_firmware.py
```

脚本路径可用环境变量覆盖：`ARDUINO_CLI`、`ARDUINO_CLI_CONFIG`、`CTAGS`、`ARDUINO_CORE`。
编译前脚本会自动把 `arduino/sdk_fix/` 里的 `user_interface.h`、`ESP8266WiFi.cpp/.h` 覆盖进核心 —— 这两个文件提供 `wifi_send_pkt_freedom` 和 softAP 兼容性补丁，漏了就编不过或功能异常。

不直接用 Arduino IDE 打开 `.ino` 的原因：arduino-cli 自带 ctags 的输出与 2.0.0 核心不兼容，会生成 `##line` 这种坏掉的预处理文件。脚本先用 ctags 生成函数原型、把 `.ino` 转成 `.cpp` 再编译，绕开这个坑。

## 目录结构

```
arduino/Wi-PWN/        固件源码（Wi-PWN.ino、data.h、Settings/Attack/Scan 等）
arduino/sdk_fix/       需要覆盖进 ESP8266 core 2.0.0 的补丁文件
web_server/html/       网页源码（Jekyll 模板、_i18n 语言包、js）
tools/web_build/       网页渲染脚本（替代原版的 auto_generate.exe）
tools/build_firmware.py 一键编译脚本
firmware/              可刷写固件 + 刷机说明
android_app/           安卓客户端源码（原版遗留）
drivers/               USB 串口驱动
pictures/              README 用图
```

网页部分原本依赖 Ruby + Jekyll，本仓库改用 `tools/web_build/build_web.py`（纯 Python，解析 front matter、`{% t %}`、`{% include %}`、`{{ }}` 过滤器），不需要装 Ruby。

## 免责声明

本项目仅供学习与授权的安全测试使用。使用者需自行确保行为合法，作者不对任何误用或由此造成的损失负责。

## 许可证

[CC BY-NC 4.0](LICENSE.MD) —— 署名、非商业性使用。二次修改请保留原作者署名。

## 致谢

- [Sam Denty (@samdenty99)](https://github.com/samdenty99) —— 原版 Wi-PWN 设计与实现
- [Stefan Kremser (@spacehuhn)](https://github.com/spacehuhn) —— DeauthDetector 与 esp8266_deauther
- [@N0vaPixel](https://github.com/N0vaPixel)、[@SaltyViper](https://github.com/SaltyViper)、[@tobozo](https://github.com/tobozo)、[@StijnSimons](https://github.com/StijnSimons)、[@LarzJ](https://github.com/LarzJ)、[@andrbmgi](https://github.com/andrbmgi)、[@SamuelKlit](https://github.com/SamuelKlit)、[@schinfo](https://github.com/schinfo)、[@ajnavarro](https://github.com/ajnavarro) —— 原版贡献者
- 各语言翻译者

---

<sub>Wi-PWN 2026 · patched by 真のBLACK · <a href="https://github.com/DXHM">github.com/DXHM</a></sub>
