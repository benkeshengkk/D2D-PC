# D2D-PC

手机用 USB 连上电脑 → 自动弹出控屏窗口 + 一键传文件的 Windows 小工具。

手机端 App 见：<https://github.com/benkeshengkk/D2D>

## 功能

- **自动控屏**：手机用 USB 连上电脑且已授权 USB 调试后，自动弹出 [scrcpy](https://github.com/Genymobile/scrcpy) 控屏窗口，可在电脑上直接操作手机。
- **导出文件**（导出到 `文档\D2D导出\<手机序列号>\<类型_时间戳>\`）：
  - 导出照片：`/sdcard/DCIM`
  - 导出截图：`/sdcard/Pictures/Screenshots`
  - 导出下载：`/sdcard/Download`
- **发送文件到手机**：选择电脑上的文件，推送到手机 `/sdcard/Download/`。
- **未授权提示**：手机弹出「允许 USB 调试」前会提示，点允许后自动连接。
- **锁屏自动解锁（可选）**：点「锁屏设置」填写纯数字锁屏密码并勾选自动解锁；手机锁屏/黑屏时自动唤醒、上滑、输入密码并回车解锁。密码用 Windows DPAPI 加密保存（`%APPDATA%\D2D-PC\settings.json`），不存明文；只在锁屏刚出现时尝试一次，失败不重试以免锁死手机。工具里也有「立即解锁一次」按钮。
- 只识别 USB 连接的设备，不会误连无线 ADB 设备。

## 使用前提

1. Windows 电脑，已安装 Python 3（带 tkinter；python.org 官方安装包自带，安装时勾选 Add python.exe to PATH）。
2. 手机已开启 **USB 调试**，且这台电脑的 ADB 公钥已被手机授权（首次连接时在手机上点「允许 USB 调试」）。
3. 下载 scrcpy **v5.1 win64**：[scrcpy-win64-v5.1.zip](https://github.com/Genymobile/scrcpy/releases/download/v5.1/scrcpy-win64-v5.1.zip)，解压后把里面的文件放到本目录的 `scrcpy\` 下，确保 `scrcpy\scrcpy.exe`、`scrcpy\adb.exe` 存在。仓库不收录这些第三方二进制文件。

目录结构：

```
D2D-PC.bat     双击启动
D2D-PC.pyw     工具本体
scrcpy\        （自行下载解压）scrcpy 5.1 win64
```

## 使用

1. 双击 `D2D-PC.bat`（无控制台窗口）。
2. 插上手机 USB 线，等自动弹出控屏窗口。
3. 在工具窗口点按钮导出照片/截图/下载，或「发送文件到手机」。

### 开机自动运行

按 `Win+R` 输入 `shell:startup` 打开启动文件夹，把 `D2D-PC.bat` 的快捷方式放进去即可。

## 隐私

- 本工具不联网上传任何数据，不包含统计或广告。
- 文件和画面只在电脑与手机之间通过 USB / ADB 传输。
- 导出的文件只保存在本机 `文档\D2D导出\` 目录。

## 许可

- GPL-3.0（见 `LICENSE`）。
- 依赖的 scrcpy（Genymobile/scrcpy）为 Apache-2.0 许可，由用户自行下载。
