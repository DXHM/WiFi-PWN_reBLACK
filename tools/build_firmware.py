"""Build the Wi-PWN firmware binary for ESP8266 (NodeMCU 4MB).

Why a wrapper instead of opening the .ino in the IDE:
  * the project must be compiled with ESP8266 core 2.0.0 (it needs the old
    wifi_send_pkt_freedom API + the patched SDK from arduino/sdk_fix)
  * arduino-cli's bundled ctags output does not match this old core, so the
    .ino prototypes are generated here and the sketch is built as a .cpp.

Environment variables (all optional, defaults point at D:\\WiPWN_build):
  ARDUINO_CLI         path to arduino-cli.exe
  ARDUINO_CLI_CONFIG  path to the arduino-cli config yaml (esp8266 core installed)
  CTAGS               path to ctags.exe
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SKETCH = os.path.join(ROOT, "arduino", "Wi-PWN")
BUILD = os.path.join(tempfile.gettempdir(), "wipwn_firmware_build")
OUT = os.path.join(ROOT, "firmware", "Wi-PWN-zh-4M.bin")

CLI = os.environ.get("ARDUINO_CLI", r"D:\WiPWN_build\arduino-cli\arduino-cli.exe")
CFG = os.environ.get("ARDUINO_CLI_CONFIG", r"D:\WiPWN_build\arduino-cli.yaml")
CTAGS = os.environ.get("CTAGS", r"D:\WiPWN_build\arduino15\packages\builtin\tools\ctags\5.8-arduino11\ctags.exe")
CORE = os.environ.get("ARDUINO_CORE",
                     r"D:\WiPWN_build\arduino15\packages\esp8266\hardware\esp8266\2.0.0")
SDKFIX = os.path.join(ROOT, "arduino", "sdk_fix")

FQBN = "esp8266:esp8266:nodemcuv2:FlashSize=4M1M,CpuFrequency=80,UploadSpeed=115200"


def generate_prototypes(ino, text):
    out = subprocess.run([CTAGS, "-u", "--language-force=c++", "-f", "-",
                          "--c++-kinds=f", "--fields=+S", ino],
                         capture_output=True, text=True, encoding="utf-8").stdout
    defs = set(re.findall(r"^[A-Za-z_][\w:<>\*&\s]*\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{", text, re.M))
    protos = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        rest = "\t".join(parts[3:])
        m_sig = re.search(r"signature:(\S.*)$", rest)
        m_type = re.search(r"typeref:typename:((?:[^:\t]|\:\:)+)", rest)
        if not m_sig:
            continue
        name = parts[0]
        if name not in defs:
            continue
        rtype = m_type.group(1).strip() if m_type else ""
        protos.append("%s %s%s;" % (rtype, name, m_sig.group(1).strip()))
    return "\n".join(sorted(set(protos), key=len))


def apply_sdk_fix():
    """Apply the patched SDK/ESP8266WiFi files from arduino/sdk_fix into the core.

    The project needs wifi_send_pkt_freedom (removed in newer SDK headers) and a
    softAP() that uses a WPA/WPA2 mixed auth mode, so the core copy must be kept
    in sync with the repo's sdk_fix folder before every compile.
    """
    pairs = [
        (os.path.join(SDKFIX, "user_interface.h"),
         os.path.join(CORE, "tools", "sdk", "include", "user_interface.h")),
        (os.path.join(SDKFIX, "ESP8266WiFi.cpp"),
         os.path.join(CORE, "libraries", "ESP8266WiFi", "src", "ESP8266WiFi.cpp")),
        (os.path.join(SDKFIX, "ESP8266WiFi.h"),
         os.path.join(CORE, "libraries", "ESP8266WiFi", "src", "ESP8266WiFi.h")),
    ]
    for src, dst in pairs:
        if not os.path.isfile(src):
            sys.exit("missing sdk_fix file: " + src)
        if not os.path.isfile(dst):
            sys.exit("core not found at " + dst)
        shutil.copy2(src, dst)
        print("sdk_fix applied:", dst)


def main():
    apply_sdk_fix()
    dst = os.path.join(BUILD, "WiPWNBuild")
    if os.path.isdir(BUILD):
        shutil.rmtree(BUILD)
    os.makedirs(dst)

    for name in os.listdir(SKETCH):
        src = os.path.join(SKETCH, name)
        if os.path.isfile(src) and os.path.splitext(name)[1].lower() not in (".bin", ".apk", ".hex", ".elf") \
                and name != "Wi-PWN.ino":
            shutil.copy2(src, os.path.join(dst, name))

    ino = os.path.join(SKETCH, "Wi-PWN.ino")
    text = open(ino, encoding="utf-8").read()
    lines = text.splitlines()
    insert_at = 0
    for i, line in enumerate(lines[:200]):
        if re.match(r'#include\s+"(data|NameList|APScan|ClientScan|Attack|Settings|SSIDList)\.h"', line.strip()):
            insert_at = i + 1
    lines.insert(insert_at, "\n// auto-generated prototypes\n" + generate_prototypes(ino, text) + "\n")
    open(os.path.join(dst, "WiWPNBuild.cpp"), "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    open(os.path.join(dst, "WiPWNBuild.ino"), "w", encoding="utf-8", newline="\n").write(
        "// entry point, real code is WiWPNBuild.cpp\nvoid setup();\nvoid loop();\n")

    cmd = [CLI, "--config-file", CFG, "compile", "--fqbn", FQBN,
           "--build-path", os.path.join(BUILD, "cache"),
           "--output-dir", os.path.join(BUILD, "out"), dst]
    print(" ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(res.stdout[-3000:])
    print(res.stderr[-2000:])
    if res.returncode != 0:
        sys.exit("compile failed")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    shutil.copy2(os.path.join(BUILD, "out", "WiPWNBuild.ino.bin"), OUT)
    print("firmware written:", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
