# -*- coding: utf-8 -*-
"""D2D 电脑端小工具：手机用 USB 连上电脑 -> 自动开 scrcpy 控屏；一键导出/发送文件；锁屏自动输入 PIN。"""
import base64
import ctypes
import json
import os
import re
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
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "D2D-PC")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
CREATE_NO_WINDOW = 0x08000000


# ---------- Windows DPAPI：锁屏密码加密保存，不写明文 ----------
class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(is_protect, data):
    if os.name != "nt":
        raise OSError("DPAPI 仅支持 Windows")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    func = crypt32.CryptProtectData if is_protect else crypt32.CryptUnprotectData
    func.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_wchar_p if is_protect else ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(_DataBlob),
    ]
    func.restype = ctypes.c_bool
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()
    if is_protect:
        ok = func(ctypes.byref(blob_in), "D2D-PC", None, None, None, 0, ctypes.byref(blob_out))
    else:
        ok = func(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise OSError("DPAPI 调用失败（错误码 %s）" % ctypes.GetLastError())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_protect(data):
    return _dpapi(True, data)


def dpapi_unprotect(data):
    return _dpapi(False, data)


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    return {
        "auto_unlock": bool(data.get("auto_unlock", False)),
        "pin_enc": data.get("pin_enc") if isinstance(data.get("pin_enc"), str) else None,
    }


def save_settings(settings):
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def get_saved_pin(settings):
    """解密已保存的 PIN；没有返回 None，解密失败抛 OSError。"""
    enc = settings.get("pin_enc")
    if not enc:
        return None
    raw = base64.b64decode(enc.encode("ascii"))
    pin = dpapi_unprotect(raw).decode("utf-8")
    if not pin.isdigit():
        raise OSError("保存的密码不是纯数字")
    return pin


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


# ---------- 锁屏检测与解锁（仅纯数字 PIN） ----------
_KEYGUARD_SHOWING = re.compile(r"KeyguardServiceDelegate\s+showing=(true|false)")


def keyguard_showing(serial):
    """查询是否处于锁屏界面；查询失败返回 None。"""
    code, out, err = adb(["-s", serial, "shell", "dumpsys", "window", "policy"], timeout=8)
    if code != 0:
        return None
    m = _KEYGUARD_SHOWING.search(out)
    if not m:
        return None
    return m.group(1) == "true"


def unlock_screen(serial, pin):
    """唤醒 -> 上滑 -> 输入数字密码 -> 回车，返回是否已解除锁屏。"""
    adb(["-s", serial, "shell", "input", "keyevent", "224"], timeout=8)  # WAKEUP
    time.sleep(0.6)
    if keyguard_showing(serial) is False:
        return True
    adb(["-s", serial, "shell", "input", "swipe", "540", "1900", "540", "300", "200"], timeout=8)
    time.sleep(0.8)
    if keyguard_showing(serial) is False:
        return True
    adb(["-s", serial, "shell", "input", "text", pin], timeout=8)
    time.sleep(0.3)
    adb(["-s", serial, "shell", "input", "keyevent", "66"], timeout=8)  # ENTER
    time.sleep(1.2)
    return keyguard_showing(serial) is False


class App:
    def __init__(self, root):
        self.root = root
        self.serial = None
        self.launched = set()
        self.busy = False
        self.unlocking = False
        self.last_states = {}
        self.last_locked = {}
        self.settings = load_settings()

        root.title("D2D 手机助手")
        root.geometry("560x470")
        root.minsize(520, 420)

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
        add(btns2, "锁屏设置", self.open_lock_settings)
        add(btns2, "立即解锁一次", lambda: self.manual_unlock())

        self.log_box = tk.Text(root, height=12, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True, padx=14, pady=(10, 12))

        auto = "开" if self.settings.get("auto_unlock") else "关"
        has_pin = "已设置" if self.settings.get("pin_enc") else "未设置"
        self.log("锁屏自动解锁：%s（密码：%s）" % (auto, has_pin))

        self.root.after(200, self.monitor_loop)

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", "[%s] %s\n" % (stamp, msg))
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(os.path.join(SETTINGS_DIR, "d2d.log"), "a", encoding="utf-8") as f:
                f.write("[%s] %s\n" % (stamp, msg))
        except Exception:
            pass

    def set_status(self, text):
        self.status.configure(text=text)

    def monitor_loop(self):
        def work():
            devs = list_usb_devices()
            self.root.after(0, lambda: self.on_devices(devs))
            self.check_lock(devs)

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
            self.last_locked = {}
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

    def check_lock(self, devs):
        """后台线程：锁屏从无到有时自动解锁一次（失败不重试，防止输错太多次锁死）。"""
        if self.unlocking:
            return
        serial = None
        if devs:
            for s, st in devs:
                if st == "device":
                    serial = s
                    break
        if not serial:
            return
        locked = keyguard_showing(serial)
        if locked is None:
            return
        prev = self.last_locked.get(serial)
        self.last_locked[serial] = locked
        if locked and prev is not True:
            if not self.settings.get("auto_unlock"):
                return
            self.auto_unlock(serial)

    def read_pin_safe(self):
        try:
            pin = get_saved_pin(self.settings)
        except Exception as e:
            self.root.after(0, lambda: self.log("读取已保存的锁屏密码失败：%s（请到「锁屏设置」重新填写）" % e))
            return None
        if not pin:
            self.root.after(0, lambda: self.log("检测到锁屏，但还没设置锁屏密码；点「锁屏设置」填写数字密码后会自动解锁"))
            return None
        return pin

    def auto_unlock(self, serial):
        pin = self.read_pin_safe()
        if not pin:
            return
        self.unlocking = True
        try:
            self.root.after(0, lambda: self.log("检测到锁屏，正在自动输入密码解锁…"))
            ok = unlock_screen(serial, pin)
            if ok:
                self.root.after(0, lambda: self.log("已自动解锁"))
            else:
                self.root.after(0, lambda: self.log("自动解锁未成功：可能是密码不对，或锁屏界面需要手动操作。已停止重试，请手动解锁后到「锁屏设置」检查密码"))
        finally:
            self.unlocking = False

    def manual_unlock(self):
        if not self.serial:
            messagebox.showinfo("D2D", "还没检测到手机")
            return
        if self.unlocking:
            messagebox.showinfo("D2D", "正在解锁，请稍等")
            return
        serial = self.serial
        pin = self.read_pin_safe()
        if not pin:
            messagebox.showinfo("D2D", "还没设置锁屏密码，请先点「锁屏设置」")
            return
        self.unlocking = True

        def work():
            try:
                locked = keyguard_showing(serial)
                if locked is False:
                    self.root.after(0, lambda: self.log("当前没有锁屏，不需要解锁"))
                    return
                self.root.after(0, lambda: self.log("正在尝试解锁…"))
                ok = unlock_screen(serial, pin)
                if ok:
                    self.root.after(0, lambda: self.log("已解锁"))
                else:
                    self.root.after(0, lambda: self.log("解锁未成功：可能密码不对，或锁屏界面需要手动操作"))
            finally:
                self.unlocking = False

        threading.Thread(target=work, daemon=True).start()

    def open_lock_settings(self):
        win = tk.Toplevel(self.root)
        win.title("锁屏自动解锁设置")
        win.geometry("460x280")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        tk.Label(win, text="锁屏密码（只支持纯数字 PIN）", anchor="w").pack(fill="x", padx=16, pady=(14, 4))
        pin_var = tk.StringVar()
        try:
            pin_var.set(get_saved_pin(self.settings) or "")
        except Exception:
            pin_var.set("")
        entry = tk.Entry(win, textvariable=pin_var, show="*", font=("Microsoft YaHei", 12))
        entry.pack(fill="x", padx=16)

        auto_var = tk.BooleanVar(value=bool(self.settings.get("auto_unlock")))
        tk.Checkbutton(win, text="检测到手机锁屏时自动输入密码并解锁", variable=auto_var, anchor="w").pack(fill="x", padx=12, pady=(12, 4))

        note = ("密码使用 Windows DPAPI 加密后保存在本机（%s），只有当前 Windows 用户能解密，不保存明文。\n"
                "自动解锁只在锁屏刚出现时尝试一次；失败不会反复重试，避免密码输错太多次被锁死。" % SETTINGS_FILE)
        tk.Label(win, text=note, justify="left", wraplength=420, fg="#555").pack(fill="x", padx=16, pady=(4, 10))

        row = tk.Frame(win)
        row.pack(fill="x", padx=12, pady=6)

        def save_and_close():
            pin = pin_var.get().strip()
            if pin and not pin.isdigit():
                messagebox.showerror("D2D", "锁屏密码只能是纯数字（PIN）", parent=win)
                return
            new_settings = dict(self.settings)
            new_settings["auto_unlock"] = bool(auto_var.get())
            if pin:
                try:
                    new_settings["pin_enc"] = base64.b64encode(dpapi_protect(pin.encode("utf-8"))).decode("ascii")
                except Exception as e:
                    messagebox.showerror("D2D", "加密保存失败，没有写入任何明文：\n%s" % e, parent=win)
                    return
            else:
                new_settings.pop("pin_enc", None)
            try:
                save_settings(new_settings)
            except Exception as e:
                messagebox.showerror("D2D", "保存设置文件失败：\n%s" % e, parent=win)
                return
            self.settings = new_settings
            self.log("锁屏设置已保存：自动解锁 %s，密码 %s" % ("开" if new_settings["auto_unlock"] else "关", "已设置" if new_settings.get("pin_enc") else "未设置"))
            if new_settings["auto_unlock"] and not new_settings.get("pin_enc"):
                messagebox.showinfo("D2D", "已保存，但还没填密码，自动解锁不会生效。", parent=win)
            win.destroy()

        def clear_pin():
            new_settings = dict(self.settings)
            new_settings.pop("pin_enc", None)
            try:
                save_settings(new_settings)
            except Exception as e:
                messagebox.showerror("D2D", "保存设置文件失败：\n%s" % e, parent=win)
                return
            self.settings = new_settings
            pin_var.set("")
            self.log("已清除保存的锁屏密码")

        tk.Button(row, text="保存", width=10, command=save_and_close).pack(side="left", padx=4)
        tk.Button(row, text="清除已存密码", command=clear_pin).pack(side="left", padx=4)
        tk.Button(row, text="取消", width=10, command=win.destroy).pack(side="right", padx=4)
        entry.focus_set()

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
