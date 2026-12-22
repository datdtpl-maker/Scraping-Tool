import os
import sys
import time
import socket
import logging
import subprocess
from pathlib import Path

# Đảm bảo đường dẫn tuyệt đối
BASE_DIR = Path(__file__).resolve().parent
os.chdir(str(BASE_DIR))

# Cấu hình log watchdog
LOG_FILE = BASE_DIR / "service_watchdog.log"
from logging.handlers import RotatingFileHandler

# Cấu hình ghi log xoay vòng tối đa 1MB (không bao giờ phình ổ cứng)
_rot_handler = RotatingFileHandler(str(LOG_FILE), maxBytes=1 * 1024 * 1024, backupCount=1, encoding="utf-8")
_rot_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_rot_handler])

LOCK_FILE = BASE_DIR / ".watchdog.lock"

def is_port_in_use(port=8080):
    """Kiểm tra socket kết nối đến port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        return s.connect_ex(('127.0.0.1', port)) == 0

def check_health(port=8080, timeout=4):
    """Kiểm tra sức khỏe cả Web Server (/api/health) và MCP Endpoint (POST /mcp)."""
    try:
        import json
        import urllib.request

        # 1. Kiểm tra Web API
        url = f"http://127.0.0.1:{port}/api/health"
        req = urllib.request.Request(url, headers={'User-Agent': 'WatchdogPing/2.1'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False

        # 2. Kiểm tra MCP Streamable HTTP Endpoint (/mcp)
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode("utf-8")
        mcp_req = urllib.request.Request(
            mcp_url,
            data=payload,
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "User-Agent": "WatchdogPing/2.1",
            },
            method="POST",
        )
        with urllib.request.urlopen(mcp_req, timeout=timeout) as mcp_resp:
            if mcp_resp.status == 200:
                return True
    except Exception:
        pass
    return False

def kill_zombie_servers(port=8080):
    """Buộc dừng mọi tiến trình treo hoặc đang chiếm dụng cổng 8080 để giải phóng cổng."""
    import psutil
    current_pid = os.getpid()
    killed = 0
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if proc.pid == current_pid:
                continue
            
            matched = False
            # 1. Quét theo port 8080
            try:
                for conn in proc.net_connections(kind='inet'):
                    if conn.laddr and conn.laddr.port == port:
                        matched = True
                        break
            except Exception:
                pass
            
            # 2. Quét theo cmdline web_server.py
            if not matched:
                cmd = " ".join(proc.info.get('cmdline') or [])
                if "web_server.py" in cmd:
                    matched = True

            if matched:
                logging.info(f"Buoc dung tien trinh treo PID {proc.pid} ({proc.name()})")
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                killed += 1
        except Exception:
            pass
    return killed

def acquire_lock():
    """Đảm bảo chỉ có duy nhất 1 tiến trình Watchdog chạy."""
    pid = os.getpid()
    if LOCK_FILE.exists():
        try:
            old_pid = int(LOCK_FILE.read_text().strip())
            import psutil
            if old_pid != pid and psutil.pid_exists(old_pid):
                sys.exit(0)
        except Exception:
            pass
    LOCK_FILE.write_text(str(pid))

def release_lock():
    if LOCK_FILE.exists():
        try:
            LOCK_FILE.unlink()
        except Exception:
            pass

def start_server_process(python_exe, server_script):
    """Khởi động tiến trình web_server.py ẩn hoàn toàn."""
    startupinfo = None
    creationflags = 0
    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        creationflags = subprocess.CREATE_NO_WINDOW | getattr(subprocess, 'DETACHED_PROCESS', 0)

    p = subprocess.Popen(
        [python_exe, server_script, "--port", "8080"],
        cwd=str(BASE_DIR),
        startupinfo=startupinfo,
        creationflags=creationflags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    logging.info(f"web_server.py da duoc bat voi PID {p.pid}")
    return p

def main():
    acquire_lock()
    logging.info(">>> KHOI DONG SERVICE WATCHDOG 24/7 (CO CHE PING 3 LAN TU RESTART) CHO SCRAPING TOOL (PORT 8080) <<<")

    python_exe = sys.executable
    if "pythonw.exe" not in python_exe.lower():
        pythonw_candidate = Path(python_exe).parent / "pythonw.exe"
        if pythonw_candidate.exists():
            python_exe = str(pythonw_candidate)

    server_script = str(BASE_DIR / "web_server.py")
    server_process = None
    failed_pings = 0

    # Nếu ban đầu chưa mở port 8080, khởi động ngay lần đầu
    if not is_port_in_use(8080):
        logging.info("Phat hien port 8080 chua mo, tien hanh khoi dong server lan dau...")
        server_process = start_server_process(python_exe, server_script)
        time.sleep(5)

    try:
        while True:
            # 1. Ping kiểm tra xem server có đang phản hồi online không
            is_online = check_health(8080)

            if is_online:
                if failed_pings > 0:
                    logging.info(f"Ping thanh cong! Server da online tro lai tren port 8080. Reset bo dem loi ve 0.")
                failed_pings = 0
            else:
                failed_pings += 1
                logging.warning(f"[CANH BAO] Ping lan {failed_pings}/3 that bai: Tool khong phan hoi tren port 8080.")

                # Nếu ping thất bại quá 3 lần liên tiếp (>= 3) -> TỰ KHỞI ĐỘNG LẠI TOOL
                if failed_pings >= 3:
                    logging.error("[BAO DONG] Ping qua 3 lan lien tiep khong thay online -> Tu dong KHOI DONG LAI TOOL ngay lap tuc!")
                    
                    # Buộc dừng các tiến trình treo trên port 8080
                    kill_zombie_servers(8080)
                    if server_process and server_process.poll() is None:
                        try:
                            server_process.kill()
                        except Exception:
                            pass
                    server_process = None
                    time.sleep(2)

                    # Bật lại tiến trình server mới
                    server_process = start_server_process(python_exe, server_script)
                    time.sleep(5)

                    # Ping xác nhận lại ngay sau khi bật
                    if check_health(8080):
                        logging.info("[THANH CONG] Tool da tu dong khoi dong lai va phan hoi online binh thuong!")
                        failed_pings = 0
                    else:
                        logging.warning("Server vua khoi dong nhung van dang khoi tao... se ping lai o chu ky tiep theo.")
                        failed_pings = 2

            # 2. Kiểm tra nếu tiến trình nội bộ thoát
            if server_process is not None and server_process.poll() is not None:
                logging.warning(f"Tien trinh server PID {server_process.pid} da ket thuc dot ngot (ma thoat: {server_process.returncode}).")
                server_process = None

            # Chu kỳ ping lặp lại mỗi 10 giây
            time.sleep(10)

    except KeyboardInterrupt:
        logging.info("Watchdog bi dung boi nguoi dung.")
    except Exception as e:
        logging.exception(f"Loi Watchdog: {e}")
    finally:
        if server_process and server_process.poll() is None:
            try:
                server_process.terminate()
            except Exception:
                pass
        release_lock()
        logging.info("Watchdog da dung.")

if __name__ == "__main__":
    main()
