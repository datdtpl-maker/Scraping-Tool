import os
import sys
import time
import socket
import urllib.request
import json
import subprocess
import winreg
from pathlib import Path

# Đảm bảo UTF-8 an toàn cho Windows Terminal
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent
os.chdir(str(BASE_DIR))

REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_ITEM_NAME = "DermKeywordHunter"
STARTUP_DIR = Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"))
STARTUP_VBS = STARTUP_DIR / "DermKeywordHunter.vbs"
LOCAL_VBS = BASE_DIR / "run_hidden.vbs"
LOCK_FILE = BASE_DIR / ".watchdog.lock"
LOG_FILE = BASE_DIR / "service_watchdog.log"
TASK_NAME = "DermKeywordHunter_KeepAlive"

def is_port_listening(port=8080):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        return s.connect_ex(('127.0.0.1', port)) == 0

def get_health(port=8080, timeout=3):
    try:
        url = f"http://127.0.0.1:{port}/api/health"
        req = urllib.request.Request(url, headers={'User-Agent': 'ServiceManager/2.0'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass
    return None

def get_pythonw():
    pythonw_exe = Path(sys.executable).parent / "pythonw.exe"
    if pythonw_exe.exists():
        return str(pythonw_exe)
    return sys.executable

def create_vbs_script():
    pythonw_exe = get_pythonw()
    script_content = f'''Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "{BASE_DIR}"
WshShell.Run """{pythonw_exe}"" ""{BASE_DIR / 'service_watchdog.py'}""", 0, False
'''
    LOCAL_VBS.write_text(script_content, encoding="utf-8")
    return LOCAL_VBS

def register_autostart():
    create_vbs_script()
    
    # 1. Thêm vào Windows Registry HKCU\Software\Microsoft\Windows\CurrentVersion\Run
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, REG_ITEM_NAME, 0, winreg.REG_SZ, f'wscript.exe "{LOCAL_VBS}"')
        winreg.CloseKey(key)
        print("[+] Da dang ky Registry khoi dong cung Windows (HKCU Run).")
    except Exception as e:
        print(f"[!] Loi dang ky Registry: {e}")

    # 2. Sao chép vào Windows Startup folder
    try:
        STARTUP_DIR.mkdir(parents=True, exist_ok=True)
        STARTUP_VBS.write_text(LOCAL_VBS.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"[+] Da tao ban sao khoi dong tai thu muc Startup: {STARTUP_VBS.name}")
    except Exception as e:
        print(f"[!] Loi tao file Startup: {e}")

    # 3. Đăng ký Windows Task Scheduler định kỳ 2 phút kiểm tra và giữ tool online 24/7
    try:
        tr_val = f'wscript.exe "{LOCAL_VBS}"'
        cmd = ['schtasks', '/create', '/tn', TASK_NAME, '/tr', tr_val, '/sc', 'minute', '/mo', '2', '/f']
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"[+] Da tao Windows Scheduled Task '{TASK_NAME}' tu dong chay ngam moi 2 phut.")
        else:
            print(f"[!] Canh bao Task Scheduler: {res.stderr.strip()}")
    except Exception as e:
        print(f"[!] Loi tao Scheduled Task: {e}")

def unregister_autostart():
    # 1. Xóa khỏi Registry
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, REG_ITEM_NAME)
        winreg.CloseKey(key)
        print("[+] Da xoa khoi Registry khoi dong.")
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"[!] Loi xoa Registry: {e}")

    # 2. Xóa khỏi Startup Folder
    try:
        if STARTUP_VBS.exists():
            STARTUP_VBS.unlink()
            print("[+] Da xoa file tai thu muc Startup.")
    except Exception as e:
        print(f"[!] Loi xoa file Startup: {e}")

    # 3. Xóa khỏi Task Scheduler
    try:
        cmd = ['schtasks', '/delete', '/tn', TASK_NAME, '/f']
        subprocess.run(cmd, capture_output=True, text=True)
        print(f"[+] Da xoa Windows Scheduled Task '{TASK_NAME}'.")
    except Exception:
        pass

def start_background_service():
    if is_port_listening(8080):
        health = get_health(8080)
        if health:
            print("[*] Tool dang chay san tren cong 8080 va phan hoi tot!")
            return True

    print("[*] Dang khoi chay tien trinh ngam (khong hien cua so cmd)...")
    create_vbs_script()

    # Xóa lock cũ nếu tiến trình trong lock không còn sống
    if LOCK_FILE.exists():
        try:
            import psutil
            old_pid = int(LOCK_FILE.read_text().strip())
            if not psutil.pid_exists(old_pid):
                LOCK_FILE.unlink()
        except Exception:
            try:
                LOCK_FILE.unlink()
            except Exception:
                pass

    pythonw_exe = get_pythonw()
    DETACHED_FLAGS = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    
    subprocess.Popen(
        [pythonw_exe, str(BASE_DIR / "service_watchdog.py")],
        cwd=str(BASE_DIR),
        creationflags=DETACHED_FLAGS,
        close_fds=True
    )

    # Cho kiem tra ket noi
    for _ in range(10):
        time.sleep(1)
        if is_port_listening(8080):
            health = get_health(8080)
            if health:
                print("[OK] He thong da khoi dong thanh cong va dang chay ngam 24/7!")
                return True
    
    print("[!] Canh bao: He thong chua phan hoi ngay, vui long kiem tra service_watchdog.log")
    return False

def stop_background_service():
    print("[*] Dang dung tien trinh chay ngam...")
    import psutil
    
    # 1. Đọc PID watchdog nếu có
    watchdog_pid = None
    if LOCK_FILE.exists():
        try:
            watchdog_pid = int(LOCK_FILE.read_text().strip())
        except Exception:
            pass

    # 2. Quét và dừng các tiến trình liên quan (web_server.py và service_watchdog.py)
    stopped_count = 0
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmd = " ".join(p.info['cmdline'] or [])
            if "service_watchdog.py" in cmd or "web_server.py" in cmd or (watchdog_pid and p.pid == watchdog_pid):
                p.terminate()
                try:
                    p.wait(timeout=2)
                except Exception:
                    p.kill()
                stopped_count += 1
        except Exception:
            pass

    if LOCK_FILE.exists():
        try:
            LOCK_FILE.unlink()
        except Exception:
            pass

    print(f"[+] Da dung {stopped_count} tien trinh Scraping-Tool.")

def ping_and_auto_restart():
    """Ping kiem tra 3 lan, neu khong thay online thi tu dong khoi dong lai tool."""
    print("\n" + "=" * 60)
    print(" 📡 KIEM TRA PING (3 LAN) & TU DONG KHOI DONG LAI")
    print("=" * 60)
    
    failed_count = 0
    for attempt in range(1, 4):
        print(f" • [Ping {attempt}/3] Dang ping http://127.0.0.1:8080/api/health...", end=" ")
        health = get_health(8080, timeout=3)
        if health and health.get("status") == "ok":
            print(f"🟢 ONLINE ({health.get('app', 'Derm Keyword Hunter')})")
            print(f"   => Tool dang hoat dong hoan hao tren port 8080.")
            print("=" * 60 + "\n")
            return True
        else:
            print("🔴 KHONG PHAN HOI (Offline)")
            failed_count += 1
            if attempt < 3:
                time.sleep(2)

    print(f"\n⚠️ KET QUA: Da ping {failed_count}/3 lan nhung tool deu KHONG ONELINE!")
    print("⚡ Kich hoat co che: TU DONG KHOI DONG LAI TOOL NGAY LAP TUC...\n")
    
    stop_background_service()
    time.sleep(2)
    success = start_background_service()
    
    if success:
        print("\n✅ DA KHOI DONG LAI TOOL THANH CONG!")
        show_status()
    else:
        print("\n❌ KHOI DONG LAI THAT BAI! Vui long kiem tra service_watchdog.log")
    return success

def show_status():
    print("\n" + "=" * 60)
    print(" 🔍 TRANG THAI DICH VU CHAY NGAM 24/7 (PORT 8080)")
    print("=" * 60)
    
    listening = is_port_listening(8080)
    health = get_health(8080)
    
    # Kiem tra watchdog lock
    watchdog_alive = False
    watchdog_pid = "Khong xac dinh"
    if LOCK_FILE.exists():
        try:
            watchdog_pid = int(LOCK_FILE.read_text().strip())
            import psutil
            watchdog_alive = psutil.pid_exists(watchdog_pid)
        except Exception:
            pass

    # Kiem tra Registry Autostart
    autostart_reg = False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ)
        val, _ = winreg.QueryValueEx(key, REG_ITEM_NAME)
        autostart_reg = True
        winreg.CloseKey(key)
    except Exception:
        pass

    autostart_startup = STARTUP_VBS.exists()

    status_str = "🟢 HOAT DONG TOT" if (listening and health) else ("🟡 DANG KHOI DONG" if listening else "🔴 DA DUNG")
    print(f" • Trang thai Server:         {status_str}")
    print(f" • Cong 8080:                 {'Dang lang nghe' if listening else 'Chua mo'}")
    print(f" • Watchdog PID:              {watchdog_pid} ({'Dang giam sat' if watchdog_alive else 'Khong hoat dong'})")
    print(f" • Tu dong chay khi bat may:  {'Co (Registry + Startup + Task Scheduler)' if (autostart_reg or autostart_startup) else 'Chua bat'}")

    if health:
        print(f" • PC Name may chu:           {health.get('pc_name')}")
        print(f" • IP mang LAN:               {health.get('lan_ip')}")
        print(f" • Duong dan truy cap LAN:    http://{health.get('pc_name')}:8080")
        print(f"                               http://{health.get('lan_ip')}:8080")
    print("=" * 60 + "\n")

if __name__ == "__main__":
    action = sys.argv[1].lower() if len(sys.argv) > 1 else "status"
    if action in ["install", "start", "enable"]:
        register_autostart()
        start_background_service()
        show_status()
    elif action in ["stop", "disable", "uninstall"]:
        unregister_autostart()
        stop_background_service()
        show_status()
    elif action == "restart":
        stop_background_service()
        time.sleep(2)
        start_background_service()
        show_status()
    elif action in ["ping", "check"]:
        ping_and_auto_restart()
    elif action == "status":
        show_status()
    else:
        print("Cach su dung: python manage_service.py [install | stop | status | restart | ping]")
