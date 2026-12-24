import os
import io
import sys
import json
import socket
import zipfile
import argparse
from pathlib import Path

# Đảm bảo UTF-8 an toàn cho Windows Terminal / cp1252
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Thêm thư mục hiện tại vào sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel
from typing import List, Any

import config
from database import init_db
from app import WebviewAPI, app_logger, APP_HTML
from mcp_server import mcp_server, create_streamable_http_app

# Khởi tạo DB SQLite
init_db()

# Khởi tạo API handler duy nhất cho hệ thống
api = WebviewAPI()

# Khởi tạo MCP Streamable HTTP App (Chuẩn Antigravity / MCP 2025-03-26)
mcp_http_app = create_streamable_http_app()

@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    async with mcp_server.session_manager.run():
        yield

# Khởi tạo FastAPI kèm vòng đời MCP
app = FastAPI(title="Scraping Tool Keyword - LAN Web & MCP Server", lifespan=lifespan)

class RPCCall(BaseModel):
    method: str
    args: List[Any] = []

def get_lan_ip():
    """Lấy địa chỉ IPv4 LAN của máy hiện tại."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Không cần kết nối thật, chỉ cần lấy IP routing ra LAN
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"

# Polyfill script tiêm vào đầu trang HTML để trình duyệt LAN gọi API thông suốt
WEB_POLYFILL = r"""
<script>
// ============================================================
// Scraping Tool Keyword - Web LAN Bridge Adapter
// Tự động giả lập window.pywebview.api qua fetch HTTP RPC
// ============================================================
if (!window.pywebview) {
    window.pywebview = {
        api: new Proxy({}, {
            get: function(target, prop) {
                return async function(...args) {
                    try {
                        const response = await fetch('/api/call', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ method: prop, args: args })
                        });
                        const data = await response.json();
                        if (!data.success && data.error) {
                            console.error('[Web Bridge Error]', prop, data.error);
                            throw new Error(data.error);
                        }
                        return data.result;
                    } catch (err) {
                        console.error('[API Fetch Failed]', prop, err);
                        throw err;
                    }
                };
            }
        })
    };

    // Hàm tải trực tiếp file CSV về máy trạm đang mở trình duyệt
    window.downloadLatestCsv = function() {
        if (!latestExportedPath) {
            alert('Chưa có báo cáo nào được xuất!');
            return;
        }
        const filename = latestExportedPath.replace(/\\/g, '/').split('/').pop();
        const downloadUrl = '/api/download/' + encodeURIComponent(filename);
        const a = document.createElement('a');
        a.href = downloadUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
    };

    // Kích hoạt pywebviewready khi trang web đã tải xong
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => {
            window.dispatchEvent(new Event('pywebviewready'));
        });
    } else {
        setTimeout(() => {
            window.dispatchEvent(new Event('pywebviewready'));
        }, 50);
    }
}
</script>
"""

# Chuẩn bị HTML giao diện đã được tiêm Polyfill và bổ sung nút tải về cho máy trạm LAN
MODIFIED_HTML = APP_HTML.replace("<head>", f"<head>\n{WEB_POLYFILL}")

# Bổ sung nút "Tải Về Máy Này" vào modal xuất file
MODAL_SEARCH = r"""<button class="btn btn-primary" onclick="openExportedFile()">📊 Mở File Excel Ngay</button>"""
MODAL_REPLACE = r"""<button class="btn btn-secondary" onclick="openExportedFile()">💻 Mở Trên Server</button>
                <button class="btn btn-primary" onclick="window.downloadLatestCsv()" style="background: linear-gradient(135deg, #10b981 0%, #059669 100%);">📥 Tải File Về Máy Này</button>"""

if MODAL_SEARCH in MODIFIED_HTML:
    MODIFIED_HTML = MODIFIED_HTML.replace(MODAL_SEARCH, MODAL_REPLACE)

@app.get("/", response_class=HTMLResponse)
async def serve_index():
    return HTMLResponse(content=MODIFIED_HTML, status_code=200)

@app.post("/api/call")
async def handle_rpc(call: RPCCall):
    method_name = call.method
    if not hasattr(api, method_name):
        return JSONResponse(status_code=400, content={"success": False, "error": f"Method '{method_name}' not found on backend."})
    
    func = getattr(api, method_name)
    try:
        if callable(func):
            result = func(*call.args)
        else:
            result = func
        return {"success": True, "result": result}
    except Exception as e:
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})

@app.get("/api/download/{filename}")
async def download_csv(filename: str):
    # Đường dẫn thư mục xuất báo cáo
    export_dir = Path(config.BASE_DIR) / "Bao_Cao_Xuat"
    file_path = export_dir / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File không tồn tại trên hệ thống!")
    return FileResponse(path=str(file_path), filename=filename, media_type="text/csv")

@app.get("/api/health")
async def health_check():
    hostname = socket.gethostname()
    lan_ip = get_lan_ip()
    return {
        "status": "ok",
        "app": "Scraping Tool Keyword",
        "pc_name": hostname,
        "lan_ip": lan_ip,
        "mcp_endpoint": f"http://{lan_ip}:8080/mcp",
        "agent_api_base": f"http://{lan_ip}:8080/api/v1/agent",
        "database": getattr(config, "DATABASE_PATH", "product_opportunities.db")
    }


# ============================================================
# EXTERNAL AGENT ACCESS API (/api/v1/agent/* — BẢO VỆ BẰNG BEARER TOKEN)
# Cho phép Agent từ project khác chung mạng LAN lấy từ khóa, phân tích AI,
# sản phẩm Thuốc Sỉ và chiến lược Soi Review một cách chuẩn xác.
# ============================================================
def _verify_agent_token(request: Request):
    expected = (getattr(config, "AGENT_ACCESS_TOKEN", "") or os.getenv("AGENT_ACCESS_TOKEN", "")).strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Agent Access Token chưa được cấu hình trên máy chủ.")
    auth_header = (request.headers.get("authorization") or "").strip()
    api_key_header = (request.headers.get("x-api-key") or "").strip()
    query_token = (request.query_params.get("token") or "").strip()

    provided = ""
    if auth_header.lower().startswith("bearer "):
        provided = auth_header[7:].strip()
    elif api_key_header:
        provided = api_key_header
    elif query_token:
        provided = query_token

    import hmac
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Unauthorized: Access Token không hợp lệ hoặc bị thiếu.")


@app.get("/api/v1/agent/overview")
async def agent_get_overview(request: Request):
    _verify_agent_token(request)
    import database
    return {
        "status": "ok",
        "server": socket.gethostname(),
        "lan_ip": get_lan_ip(),
        "keyword_stats": database.get_stats(),
        "thuocsi_stats": database.get_thuocsi_stats("VDCL"),
        "research_topics": [
            {"id": t.get("id"), "name": t.get("name"), "description": t.get("description", "")}
            for t in database.get_research_topics()
        ],
        "recent_sessions": database.get_all_topics()[:15],
    }


@app.get("/api/v1/agent/topics")
async def agent_get_topics(request: Request):
    _verify_agent_token(request)
    import database
    return {
        "status": "ok",
        "research_topics": database.get_research_topics(),
        "scan_sessions": database.get_all_topics(),
    }


@app.get("/api/v1/agent/keywords")
async def agent_get_keywords(
    request: Request,
    min_score: float = 6.0,
    limit: int = 50,
    session_id: str = "",
    search: str = "",
    intent: str = "",
):
    _verify_agent_token(request)
    import database
    sid = session_id.strip() if session_id and session_id.strip() != "all" else None
    rows = database.get_top_opportunities(
        min_score=float(min_score),
        limit=max(1, min(int(limit), 500)),
        session_id=sid,
        search_query=search.strip(),
        search_intent=intent.strip().upper(),
    )
    return {
        "status": "ok",
        "count": len(rows),
        "filters": {"min_score": min_score, "session_id": sid or "all", "search": search, "intent": intent},
        "keywords": [
            {
                "keyword": r.get("keyword"),
                "entity_name": r.get("entity_name"),
                "opportunity_score": r.get("opportunity_score"),
                "search_volume": r.get("search_volume"),
                "search_intent": r.get("search_intent"),
                "competition_level": r.get("competition_level"),
                "category": r.get("category"),
                "topic": r.get("topic"),
                "session_id": r.get("session_id"),
                "is_product_to_sell": bool(r.get("is_product_to_sell")),
                "ai_summary": r.get("ai_summary"),
                "created_at": r.get("created_at"),
            }
            for r in rows
        ],
    }


@app.get("/api/v1/agent/thuocsi")
async def agent_get_thuocsi(
    request: Request,
    verdict: str = "all",
    search: str = "",
    only_selected: bool = False,
    sort_by: str = "score_desc",
    limit: int = 100,
    offset: int = 0,
):
    _verify_agent_token(request)
    import database
    items = database.get_thuocsi_products(
        category_tag="VDCL",
        verdict=verdict,
        search=search,
        limit=max(1, min(int(limit), 500)),
        only_selected=bool(only_selected),
        sort_by=sort_by,
        offset=max(0, int(offset)),
    )
    return {
        "status": "ok",
        "stats": database.get_thuocsi_stats("VDCL"),
        "count": len(items),
        "products": items,
    }


@app.get("/api/v1/agent/reviews")
async def agent_get_reviews(request: Request, limit: int = 20, search: str = ""):
    _verify_agent_token(request)
    import database
    audits = database.get_review_audits(limit=max(1, min(int(limit), 100)), search=search.strip())
    return {
        "status": "ok",
        "count": len(audits),
        "audits": audits,
    }

@app.get("/api/mcp-info")
async def get_mcp_info(request: Request):
    lan_ip = get_lan_ip()
    host_header = request.headers.get("host") or f"{lan_ip}:8080"
    # Nếu người dùng truy cập từ localhost thì vẫn ưu tiên hiển thị IP LAN để dùng cho máy khác
    if host_header.startswith("127.0.0.1") or host_header.startswith("localhost"):
        port_part = host_header.split(":")[1] if ":" in host_header else "8080"
        mcp_url = f"http://{lan_ip}:{port_part}/mcp"
    else:
        mcp_url = f"http://{host_header}/mcp"
    return {
        "mcp_url": mcp_url,
        "server_name": "keyword-hunter",
        "transport": "streamable-http",
        "config_snippet": {
            "mcpServers": {
                "keyword-hunter": {
                    "url": mcp_url
                }
            }
        }
    }

@app.get("/api/download-mcp-installer")
async def download_mcp_installer(request: Request):
    """Tạo động file Ket_Noi_Antigravity.bat giúp bất kỳ máy Windows nào kết nối 1-Click vào MCP Server."""
    lan_ip = get_lan_ip()
    host_header = request.headers.get("host") or f"{lan_ip}:8080"
    if host_header.startswith("127.0.0.1") or host_header.startswith("localhost"):
        port_part = host_header.split(":")[1] if ":" in host_header else "8080"
        mcp_url = f"http://{lan_ip}:{port_part}/mcp"
    else:
        mcp_url = f"http://{host_header}/mcp"

    bat_content = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title Ket Noi 1-Click Keyword Hunter MCP cho Antigravity\r\n"
        "echo ============================================================\r\n"
        "echo   KET NOI 1-CLICK: SCRAPING TOOL KEYWORD MCP SERVER\r\n"
        f"echo   Endpoint: {mcp_url}\r\n"
        "echo ============================================================\r\n"
        "echo.\r\n"
        "powershell -NoProfile -ExecutionPolicy Bypass -Command \""
        "$cfgDir = Join-Path $env:USERPROFILE '.gemini\\config'; "
        "if (!(Test-Path $cfgDir)) { New-Item -ItemType Directory -Path $cfgDir -Force | Out-Null }; "
        "$cfgFile = Join-Path $cfgDir 'mcp_config.json'; "
        "if (Test-Path $cfgFile) { "
        "  try { $json = Get-Content $cfgFile -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $json = [PSCustomObject]@{} } "
        "} else { $json = [PSCustomObject]@{} }; "
        "if (-not ($json.PSObject.Properties.Name -contains 'mcpServers') -or $null -eq $json.mcpServers) { "
        "  $json | Add-Member -NotePropertyName 'mcpServers' -NotePropertyValue ([PSCustomObject]@{}) -Force "
        "}; "
        f"$entry = [PSCustomObject]@{{ url = '{mcp_url}' }}; "
        "$json.mcpServers | Add-Member -NotePropertyName 'keyword-hunter' -NotePropertyValue $entry -Force; "
        "$json | ConvertTo-Json -Depth 10 | Set-Content -Path $cfgFile -Encoding UTF8; "
        "Write-Host '[OK] Da luu cau hinh thanh cong vao:' $cfgFile -ForegroundColor Green\"\r\n"
        "echo.\r\n"
        "echo [BUOC CUOI]: Khoi dong lai Antigravity (hoac mo cua so chat moi) de bat dau su dung!\r\n"
        "echo.\r\n"
        "pause\r\n"
    )

    return PlainTextResponse(
        content=bat_content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename=Ket_Noi_Antigravity.bat"},
    )

@app.get("/api/download-chrome-extension")
async def download_chrome_extension():
    """Đóng gói thư mục chrome_extension thành file .zip để máy khác trong LAN tải về cài 1-Click."""
    from fastapi.responses import StreamingResponse
    ext_dir = BASE_DIR / "chrome_extension"
    if not ext_dir.exists():
        raise HTTPException(status_code=404, detail="Thư mục chrome_extension chưa tồn tại!")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in ext_dir.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=f"SoiReview_Extension/{file_path.relative_to(ext_dir)}")
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=SoiReview_Chrome_Extension.zip"},
    )

@app.options("/api/review-ingest")
async def review_ingest_preflight():
    return JSONResponse(
        content={"ok": True},
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        },
    )

@app.post("/api/review-ingest")
async def review_ingest(request: Request):
    """Nhận danh sách review hút trực tiếp từ Chrome Bookmarklet trên Shopee/TikTok Shop (hỗ trợ CORS)."""
    try:
        body = await request.json()
        product_name = str(body.get("product_name") or "").strip()
        product_url = str(body.get("product_url") or "").strip()
        raw_reviews = body.get("reviews") or body.get("raw_reviews") or ""
        is_mall = bool(body.get("is_mall", False))
        shop_age = body.get("shop_age_months")
        if isinstance(raw_reviews, list):
            raw_reviews = json.dumps(raw_reviews, ensure_ascii=False)
        res = api.audit_product_reviews(product_name, raw_reviews, product_url, is_mall, shop_age)
        return JSONResponse(
            content={"success": bool(res.get("success")), "result": res},
            headers={"Access-Control-Allow-Origin": "*"},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": str(exc)},
            headers={"Access-Control-Allow-Origin": "*"},
        )

# Gắn MCP Streamable HTTP Endpoint (/mcp) vào FastAPI (đặt sau cùng để không che route /api/*)
app.mount("/", mcp_http_app)

def run_server(host="0.0.0.0", port=8080):
    hostname = socket.gethostname()
    lan_ip = get_lan_ip()
    
    print("\n" + "=" * 65)
    print(" [*] SCRAPING TOOL KEYWORD - WEB LAN & MCP SERVER DANG HOAT DONG")
    print("=" * 65)
    print(f" - Ten may chu (PC Name): {hostname}")
    print(f" - Dia chi IP mang LAN:  {lan_ip}")
    print(f" - Cong dich vu (Port):  {port}")
    print("-" * 65)
    print(" [>] DUONG DAN TRUY CAP TRINH DUYET (CHROME / EDGE / BRAVE):")
    print(f"   [1] May chu (Local):          http://localhost:{port}")
    print(f"   [2] May tinh chung mang LAN:  http://{hostname}:{port}")
    print(f"   [3] IP truc tiep LAN:         http://{lan_ip}:{port}")
    print("-" * 65)
    print(" [>] ENDPOINT MCP CHO ANTIGRAVITY (STREAMABLE HTTP 2025-03-26):")
    print(f"   [MCP] URL ket noi tu moi may: http://{lan_ip}:{port}/mcp")
    print("=" * 65)
    print(" Nhan Ctrl + C de dung may chu.\n")
    
    uvicorn.run(app, host=host, port=port, log_level="warning")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy Web Server Scraping-Tool cho mạng LAN")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="Địa chỉ Host (mặc định 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="Cổng port gán cho tool (mặc định 8080)")
    args = parser.parse_args()
    
    run_server(host=args.host, port=args.port)
