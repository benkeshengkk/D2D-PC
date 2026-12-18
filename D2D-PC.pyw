# -*- coding: utf-8 -*-
"""D2D 电脑端小工具：手机用 USB 连上电脑 -> 自动开 scrcpy 控屏；一键导出/发送文件。"""
import os
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

BASE = os.path.dirname(os.path.abspath(__file__))
SCRCPY_DIR = os.path.join(BASE, "scrcpy")
ADB = os.path.join(SCRCPY_DIR, "adb.exe")
SCRCPY = os.path.join(SCRCPY_DIR, "scrcpy.exe")
EXPORT_ROOT = os.path.join(os.path.expanduser("~"), "Documents", "D2D导出")
CREATE_NO_WINDOW = 0x08000000


def adb(args, timeout=120):
    try:
        r = subprocess.run(
            [ADB] + args,
            capture_output=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        out = (r.stdout or b"").decode("utf-8", "replace")
        err = (r.stderr or b"").decode("utf-8", "replace")
        return r.returncode, out, err
    except subprocess.TimeoutExpired:
        return 124, "", "超时"
    except Exception as e:
        return 1, "", str(e)


def list_usb_devices():
    """返回 [(serial, state)]，只包含 USB 设备（排除无线 adb 的 :端口 和 mDNS 名）。"""
    code, out, err = adb(["devices"], timeout=10)
    if code != 0:
        return None
    res = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if ":" in serial or serial.startswith("adb-"):
            continue
        res.append((serial, state))
    return res


class App:
    def __init__(self, root):
        self.root = root
        self.serial = None
        self.launched = set()
        self.busy = False
        self.last_states = {}

        root.title("D2D 手机助手")
        root.geometry("560x430")
        root.minsize(520, 380)

        self.status = tk.Label(root, text="等待手机通过 USB 连接…", font=("Microsoft YaHei", 13, "bold"), anchor="w")
        self.status.pack(fill="x", padx=14, pady=(14, 4))

        self.hint = tk.Label(root, text="手机连上电脑后会自动弹出控屏窗口（需已授权 USB 调试）", anchor="w", fg="#555")
        self.hint.pack(fill="x", padx=14, pady=(0, 10))

        btns = tk.Frame(root)
        btns.pack(fill="x", padx=12)

        def add(parent, text, cmd):
            b = tk.Button(parent, text=text, height=1, command=cmd)
            b.pack(side="left", padx=4, pady=4, expand=True, fill="x")
            return b

        add(btns, "重新控屏", self.launch_scrcpy)
        add(btns, "导出照片", lambda: self.export_remote("/sdcard/DCIM", "照片_DCIM"))
        add(btns, "导出截图", lambda: self.export_remote("/sdcard/Pictures/Screenshots", "截图"))
        add(btns, "导出下载", lambda: self.export_remote("/sdcard/Download", "下载"))
        add(btns, "发送文件到手机", self.send_files)

        btns2 = tk.Frame(root)
        btns2.pack(fill="x", padx=12)
        add(btns2, "打开导出目录", self.open_export)
        add(btns2, "刷新设备", self.refresh_now)

        self.log_box = tk.Text(root, height=12, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True, padx=14, pady=(10, 12))

        self.root.after(200, self.monitor_loop)

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", "[%s] %s\n" % (stamp, msg))
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def set_status(self, text):
        self.status.configure(text=text)

    def monitor_loop(self):
        def work():
            devs = list_usb_devices()
            self.root.after(0, lambda: self.on_devices(devs))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(1500, self.monitor_loop)

    def on_devices(self, devs):
        if devs is None:
            self.set_status("找不到 ADB，检查 scrcpy 目录是否完整")
            return
        if not devs:
            if self.serial is not None:
                self.log("手机已断开")
            self.serial = None
            self.launched.clear()
            self.last_states = {}
            self.set_status("等待手机通过 USB 连接…")
            return
        for serial, state in devs:
            prev = self.last_states.get(serial)
            self.last_states[serial] = state
            if state == "unauthorized":
                self.set_status("设备 %s 未授权：请在手机上点「允许 USB 调试」" % serial)
                if prev != "unauthorized":
                    self.log("设备未授权，等待手机上点允许")
            elif state == "device":
                if self.serial != serial:
                    self.log("已连接: %s" % serial)
                self.serial = serial
                self.set_status("已连接: %s" % serial)
                if serial not in self.launched and not self.busy:
                    self.launched.add(serial)
                    self.launch_scrcpy(silent=True)
            else:
                self.set_status("设备状态: %s (%s)" % (state, serial))

    def refresh_now(self):
        self.launched.clear()
        for s, st in (list_usb_devices() or []):
            if st == "device":
                self.serial = s
                self.log("手动刷新，重新控屏: %s" % s)
                self.launch_scrcpy()
                return
        self.log("没找到状态为 device 的 USB 设备")

    def launch_scrcpy(self, silent=False):
        if not self.serial:
            if not silent:
                messagebox.showinfo("D2D", "还没检测到手机，先插上 USB 线并允许调试")
            return
        if not os.path.isfile(SCRCPY):
            messagebox.showerror("D2D", "找不到 scrcpy.exe：%s" % SCRCPY)
            return
        try:
            subprocess.Popen(
                [SCRCPY, "-s", self.serial, "--window-title", "D2D - " + self.serial],
                cwd=SCRCPY_DIR,
                creationflags=CREATE_NO_WINDOW,
            )
            self.log("已打开控屏窗口: %s" % self.serial)
        except Exception as e:
            self.log("打开控屏失败: %s" % e)

    def need_device(self):
        if not self.serial:
            messagebox.showinfo("D2D", "还没检测到手机")
            return False
        if self.busy:
            messagebox.showinfo("D2D", "正在传输，请稍等")
            return False
        return True

    def export_remote(self, remote, label):
        if not self.need_device():
            return
        self.busy = True
        serial = self.serial
        stamp = time.strftime("%Y%m%d_%H%M%S")
        dest = os.path.join(EXPORT_ROOT, serial, "%s_%s" % (label, stamp))
        os.makedirs(dest, exist_ok=True)

        def work():
            self.root.after(0, lambda: self.log("开始导出 %s → %s" % (remote, dest)))
            code, out, err = adb(["pull", remote, dest], timeout=1800)
            msg = (out + "\n" + err).strip().splitlines()
            tail = msg[-1] if msg else ""
            if code == 0:
                self.root.after(0, lambda: self.log("导出完成: %s" % tail))
            else:
                self.root.after(0, lambda: self.log("导出失败: %s" % (tail or err)))
                self.root.after(0, lambda: messagebox.showerror("D2D", "导出失败：\n%s" % (tail or err)))
            self.busy = False
            try:
                os.startfile(os.path.join(EXPORT_ROOT, serial))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def send_files(self):
        if not self.need_device():
            return
        files = filedialog.askopenfilenames(title="选择要发到手机 Download 目录的文件")
        if not files:
            return
        self.busy = True
        serial = self.serial

        def work():
            ok = 0
            for f in files:
                self.root.after(0, lambda f=f: self.log("发送: %s" % os.path.basename(f)))
                code, out, err = adb(["push", f, "/sdcard/Download/"], timeout=1800)
                if code == 0:
                    ok += 1
                else:
                    self.root.after(0, lambda e=err: self.log("发送失败: %s" % e.strip()))
            self.root.after(0, lambda: self.log("发送完成 %d/%d，文件在手机 Download 目录" % (ok, len(files))))
            self.busy = False
        threading.Thread(target=work, daemon=True).start()

    def open_export(self):
        os.makedirs(EXPORT_ROOT, exist_ok=True)
        try:
            os.startfile(EXPORT_ROOT)
        except Exception as e:
            messagebox.showerror("D2D", str(e))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
