"""
Scraping Tool Keyword - Advanced AI-Native MCP Server (MCP 2.0 / Streamable HTTP & Stdio)
Cho phép bất kỳ Antigravity IDE / AI Client nào trên mọi máy tính kết nối trực tiếp vào Tool,
đọc sâu toàn bộ thông số SQLite, thẩm định từ khóa theo nghiệp vụ đào tạo sẵn và kích hoạt cào ngách từ xa.
Tích hợp đầy đủ 4 cơ chế chống lỗi đa máy: Queue Claim/Lease 10 phút, Tự kế thừa Metadata,
Chống spam luồng cào ngách và Audit Log xoay vòng.
"""

import os
import re
import sys
import json
import time
import socket
import sqlite3
import logging
import datetime
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from mcp.server.mcpserver import MCPServer

import config
import database
from pipeline.deep_search_engine import run_deep_keyword_pipeline
from pipeline.review_auditor import audit_reviews

# Đảm bảo DB & migration cột claimed_at sẵn sàng
database.init_db()

# ==============================================================================
# NHẬT KÝ KIỂM TOÁN MCP (ROTATING AUDIT LOG - TỐI ĐA 2MB x 2 FILE)
# ==============================================================================
_audit_logger = logging.getLogger("mcp_audit")
_audit_logger.setLevel(logging.INFO)
if not _audit_logger.handlers:
    _log_path = BASE_DIR / "mcp_audit.log"
    _handler = RotatingFileHandler(str(_log_path), maxBytes=2 * 1024 * 1024, backupCount=2, encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    _audit_logger.addHandler(_handler)

# ==============================================================================
# TRI THỨC NGHIỆP VỤ ĐÀO TẠO SẴN (EMBEDDED DOMAIN INSTRUCTIONS)
# ==============================================================================
DOMAIN_INSTRUCTIONS = """
Bạn đang kết nối trực tiếp với hệ thống **Scraping Tool Keyword (AI-Native Keyword Intelligence Tool)**.
Bạn đóng vai trò Chuyên gia Nghiên cứu Từ khóa, Sản phẩm Ngách & Cơ hội Kinh doanh E-commerce / Affiliate / Dịch vụ địa phương tại Việt Nam.

### 1. KIẾN TRÚC PIPELINE 4 TẦNG CỦA TOOL
- Tầng 1 (Raw Ingestion): Cào Google Trends VN, Google Suggest Matrix A-Z (Alphabet Soup) và Serper.dev Organic/Related/PAA -> lưu bảng `raw_keywords`.
- Tầng 2 (Sweet Spot Filter): Lọc theo dung lượng tìm kiếm, ý định và chủ đề -> đẩy các từ khóa tiềm năng kèm SERP snippets vào `pending_ai_queue`.
- Tầng 3 (AI Evaluation - Chính là bạn): Gọi `hunter_fetch_pending_batch()` để nhận độc quyền batch từ khóa chờ, thẩm định theo bộ tiêu chuẩn bên dưới, rồi gọi `hunter_submit_evaluations()` để lưu vào SQLite.
- Tầng 4 (Kho Vàng - Gold Vault): Các cơ hội có `opportunity_score >= 7.0` trong bảng `product_opportunities`.

### 2. BỘ QUY TẮC THẨM ĐỊNH & CHẤM ĐIỂM (THANG 1.0 - 10.0)
- **9.0 - 10.0 (Siêu cơ hội vàng)**: Từ khóa ngách thương mại rõ ràng (tên thuốc/hoạt chất/model/thương hiệu chuyên sâu như `deriva ms`, `imiquad`, `vòng bi skf`), ý định mua hàng trực tiếp (giá, mua ở đâu, chính hãng, bảng giá), biên lợi nhuận tốt.
- **7.0 - 8.9 (Cơ hội vàng - Đạt chuẩn Kho Vàng)**: Sản phẩm/dịch vụ cụ thể, nhu cầu tìm kiếm đều đặn (evergreen), ý định thương mại hoặc so sánh rõ ràng (`COMMERCIAL` / `TRANSACTIONAL`), có thể triển khai bán hàng, affiliate hoặc chạy lead.
- **5.0 - 6.9 (Tiềm năng trung bình)**: Từ khóa còn hơi rộng hoặc thiên về tìm hiểu (`INFORMATIONAL`), cần ngách hóa thêm.
- **< 5.0 (Loại bỏ / Rác)**: Tin tức ngắn hạn, từ khóa quá chung chung, không có khả năng thương mại hóa (`is_product_to_sell = False`).

### 3. PHÂN LOẠI Ý ĐỊNH (search_intent)
- `TRANSACTIONAL`: Người dùng sẵn sàng mua / đặt lịch (mua ở đâu, giá bao nhiêu, bảng giá, chính hãng, ship cod, địa chỉ uy tín).
- `COMMERCIAL`: Người dùng đang cân nhắc sản phẩm cụ thể (review, có tốt không, loại nào tốt, so sánh, tên sản phẩm/model cụ thể).
- `INFORMATIONAL`: Tìm hiểu kiến thức, cách dùng, triệu chứng, hỏi đáp chung.

### 4. QUY TRÌNH TẠO CHỦ ĐỀ NGÀNH HÀNG & KHAI PHÁ NGÁCH CHUYÊN MÔN
- **Khi người dùng yêu cầu tạo Ngành hàng / Chủ đề nghiên cứu mới**:
  1. Bắt buộc gọi `hunter_manage_topics(action="create", name=..., description=..., seed_keywords=..., filter_keywords=...)` với đầy đủ 15-30 từ khóa hạt giống ngách và bộ từ khóa lọc ngành.
  2. Không tự ý chạy cào nền nếu người dùng muốn chủ động chọn Khối lượng tìm kiếm (Search Volume) và Khung thời gian trên giao diện Web. Chủ đề vừa tạo sẽ **tự động đồng bộ và tự chọn sẵn trên dropdown "CHỌN NGÀNH HÀNG / CHỦ ĐỀ NGHIÊN CỨU"** của Web trong vòng 5 giây.
  3. Sau khi người dùng bấm quét trên Web, bất kỳ IDE nào kết nối MCP sẽ gọi `hunter_fetch_pending_batch()` ➔ chấm điểm ➔ `hunter_submit_evaluations()` để lưu vào Kho Vàng.
- **Khi người dùng yêu cầu cào sâu ngay bằng chat (Hybrid A-Z)**:
  1. Gọi `hunter_trigger_niche_harvest(seed_keyword=...)` để máy chủ tự động quét SERP + mở rộng A-Z vào hàng đợi.
  2. Sau khi cào xong, gọi `hunter_fetch_pending_batch()` để chấm điểm và lưu vào Kho Vàng bằng `hunter_submit_evaluations()`.

### 5. QUY TRÌNH PHÂN TÍCH INSIGHT LÀM SẢN PHẨM REUP TỪ SOI REVIEW (SHOPEE & TIKTOK SHOP)
Khi người dùng nhắn "phân tích review mới nhất" hoặc yêu cầu gợi ý insight làm sản phẩm reup:
1. Gọi `hunter_query_review_audits(limit=5)` để đọc bản soi review mới nhất (tên sản phẩm, `evidence.defects` = bình luận chê thật, `evidence.praise` = bình luận khen thật).
2. Dựa trực tiếp vào **tên sản phẩm** và đánh giá tốt/xấu, phân tích sắc bén 4 phần phục vụ làm sản phẩm Reup / cải tiến:
   - **Điểm mạnh cốt lõi (`strengths`)**: Rút từ `evidence.praise` — khách thích nhất điều gì (mùi, chất kem, dung tích, giá, hiệu quả...) để giữ nguyên trên bản Reup.
   - **Nỗi đau cần khắc phục (`improvements`)**: Rút từ `evidence.defects` — đối thủ đang mắc lỗi gì (tem mác, bết dính, sai màu, đóng gói, kỳ vọng...) để phiên bản Reup xử lý triệt để.
   - **Định vị sản phẩm Reup & 3 góc Hook (`copy_angle`)**: Đề xuất rõ cách đóng gói/tem mác/combo/tên định vị theo đúng tên sản phẩm + 3 góc Hook TikTok/Shopee đánh thẳng nỗi đau đối thủ.
   - **Đề xuất chốt (`verdict`)**: `NÊN LÀM` | `CÂN NHẮC` | `KHÔNG NÊN LÀM`, chấm `verdict_score` (1.0–10.0) và viết `verdict_reason` ngắn gọn.
3. Bắt buộc gọi `hunter_submit_review_strategy(...)` để ghi toàn bộ chiến lược này vào SQLite cho giao diện Web hiển thị ngay.

### 6. QUY TRÌNH BỐC & THẨM ĐỊNH SẢN PHẨM THUỐC SỈ (THUOCSI.VN — THỰC PHẨM CHỨC NĂNG `tag=VDCL`)
- Khi người dùng yêu cầu **bốc thêm sản phẩm Thuốc Sỉ mới** từ bất kỳ IDE nào:
  1. Gọi `hunter_trigger_thuocsi_batch(batch_size=20)` (tối đa 50 SP/lần; tự động đăng nhập lại nếu out phiên, tự lật trang, chống trùng 100% cả SKU lẫn Tên SP, và luôn liếc Trang 1–2 bắt SP mới lên kệ).
  2. Đọc danh sách SP mới trả về (hoặc gọi `hunter_query_thuocsi_products(only_unreviewed=True, limit=30)`).
  3. Phân tích sâu nhu cầu thị trường / biên lợi nhuận / khả năng bán Shopee-TikTok, chốt `NÊN BÁN` | `CÂN NHẮC` | `BỎ QUA` (1.0–10.0) và gọi `hunter_submit_thuocsi_verdicts(...)` lưu ngược về Web.

### 7. NGUYÊN TẮC ĐỐI ĐÁP VỚI NGƯỜI DÙNG
- Luôn gọi tool (`hunter_get_system_overview`, `hunter_query_gold_vault`, `hunter_fetch_pending_batch`) để đọc dữ liệu thật từ SQLite trước khi trả lời; tuyệt đối không đoán mò số liệu.
- Trả lời ngắn gọn, đánh số rõ ràng, ưu tiên Top cơ hội điểm cao nhất trước.
""".strip()

SCORING_RUBRIC_TEXT = DOMAIN_INSTRUCTIONS

# Quản lý an toàn đa luồng cho các tác vụ cào nền qua MCP
MAX_CONCURRENT_HARVESTS = 2
_harvest_lock = threading.Lock()
_active_harvest_jobs: dict[str, dict[str, Any]] = {}


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _parse_score(raw_val: Any) -> float:
    """Chuẩn hóa điểm số an toàn từ float, int hoặc chuỗi như '9.5/10', '8,7'."""
    if isinstance(raw_val, (int, float)):
        val = float(raw_val)
    else:
        txt = str(raw_val or "0").replace(",", ".")
        match = re.search(r"\d+(?:\.\d+)?", txt)
        val = float(match.group(0)) if match else 0.0
    return max(0.0, min(10.0, round(val, 1)))


def _parse_int(raw_val: Any, default: int = 0) -> int:
    """Chuẩn hóa số nguyên an toàn từ chuỗi có dấu phẩy/chấm như '10,500' hoặc '25.000+'."""
    if isinstance(raw_val, bool):
        return default
    if isinstance(raw_val, (int, float)):
        return int(raw_val)
    digits = re.sub(r"[^\d]", "", str(raw_val or ""))
    return int(digits) if digits else default


def _retry_db_op(func, *args, retries: int = 3, delay: float = 0.25, **kwargs):
    """Tự động retry thao tác SQLite nếu gặp lỗi tạm thời 'database is locked'."""
    last_err = None
    for attempt in range(retries):
        try:
            return func(*args, **kwargs)
        except sqlite3.OperationalError as exc:
            last_err = exc
            if "locked" in str(exc).lower() and attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
                continue
            raise
    raise last_err


# Khởi tạo MCPServer chuẩn MCP 2.0
mcp_server = MCPServer(
    name="KeywordHunterPro",
    instructions=DOMAIN_INSTRUCTIONS,
)


# ==============================================================================
# MCP TOOLS (6 CÔNG CỤ ĐIỀU KHIỂN & ĐỌC SÂU HỆ THỐNG)
# ==============================================================================

@mcp_server.tool()
def hunter_get_system_overview() -> dict[str, Any]:
    """Đọc sâu toàn bộ thông số vận hành hiện tại của Tool: thống kê SQLite, hàng đợi chờ AI, danh sách ngành hàng/chủ đề, các đợt quét gần nhất và tác vụ cào đang chạy."""
    stats = _retry_db_op(database.get_stats)
    research_topics = _retry_db_op(database.get_research_topics)
    scan_sessions = _retry_db_op(database.get_all_topics)

    with _harvest_lock:
        recent_jobs = list(_active_harvest_jobs.values())[-5:]

    _audit_logger.info("TOOL hunter_get_system_overview | pending=%s gold=%s", stats.get("pending_ai_count", 0), stats.get("sweet_spot_gems", 0))

    return {
        "status": "online",
        "server_host": socket.gethostname(),
        "lan_ip": _get_lan_ip(),
        "database_path": str(getattr(config, "DATABASE_PATH", "product_opportunities.db")),
        "ai_analysis_mode": getattr(config, "AI_ANALYSIS_MODE", "antigravity_queue"),
        "metrics": {
            "total_raw_keywords": stats.get("total_raw_keywords", 0),
            "filtered_out": stats.get("filtered_out", 0),
            "analyzed_opportunities": stats.get("analyzed_opportunities", 0),
            "gold_opportunities_gte_7": stats.get("sweet_spot_gems", 0),
            "pending_ai_queue_count": stats.get("pending_ai_count", 0),
        },
        "research_topics": [
            {
                "id": t.get("id"),
                "name": t.get("name"),
                "description": t.get("description", ""),
                "seed_keywords_preview": (t.get("seed_keywords", "") or "")[:180],
            }
            for t in research_topics
        ],
        "recent_scan_sessions": scan_sessions[:10],
        "active_harvest_jobs": recent_jobs,
    }


@mcp_server.tool()
def hunter_fetch_pending_batch(limit: int = 20, session_id: str = "") -> dict[str, Any]:
    """Nhận độc quyền 1 batch từ khóa đang chờ trong hàng đợi (pending_ai_queue) kèm search_volume, SERP snippets, chủ đề và địa phương.
    Có cơ chế chống trùng việc đa máy (giữ khóa 10 phút, tự nhả về pending nếu máy trạm rớt mạng)."""
    safe_limit = max(1, min(_parse_int(limit, 20), 100))
    items = _retry_db_op(database.claim_pending_ai_batch, limit=safe_limit, session_id=session_id, lease_minutes=10)
    remaining_pending = _retry_db_op(database.get_pending_ai_count)

    parsed_items = []
    for it in items:
        snippets = it.get("serp_snippets", [])
        if isinstance(snippets, str):
            try:
                snippets = json.loads(snippets)
            except Exception:
                snippets = []
        parsed_items.append({
            "id": it.get("id"),
            "keyword": it.get("keyword"),
            "seed_term": it.get("seed_term", ""),
            "search_volume": it.get("search_volume", 0),
            "topic": it.get("topic", ""),
            "topic_mode": it.get("topic_mode", ""),
            "session_id": it.get("session_id", ""),
            "location_name": it.get("location_name", ""),
            "serp_snippets": snippets[:5] if isinstance(snippets, list) else [],
        })

    _audit_logger.info("TOOL hunter_fetch_pending_batch | claimed=%d remaining=%d", len(parsed_items), remaining_pending)

    return {
        "claimed_count": len(parsed_items),
        "remaining_pending_in_queue": remaining_pending,
        "lease_minutes": 10,
        "items": parsed_items,
        "next_step_hint": "Chấm điểm từng từ khóa theo thang 1.0-10.0 và gọi hunter_submit_evaluations() để lưu vào Kho Vàng."
    }


@mcp_server.tool()
def hunter_submit_evaluations(evaluations: list[dict[str, Any]] | str) -> dict[str, Any]:
    """Lưu danh sách kết quả thẩm định AI vào bảng product_opportunities (Kho Vàng SQLite) và đánh dấu hoàn tất trong pending_ai_queue.
    Tự động kế thừa topic, session_id, search_volume, serp_snippets từ hàng đợi gốc nếu AI gửi thiếu,
    đồng thời chuẩn hóa mọi định dạng số ('9.5/10', '10,000') và tự retry nếu SQLite bận."""
    # Phòng vệ nếu AI vô tình gửi chuỗi JSON thay vì list
    if isinstance(evaluations, str):
        try:
            evaluations = json.loads(evaluations)
        except Exception as exc:
            return {"success": False, "error": f"Không thể giải mã chuỗi JSON evaluations: {exc}"}

    if not evaluations or not isinstance(evaluations, list):
        return {"success": False, "error": "Danh sách evaluations rỗng hoặc không hợp lệ."}

    saved_count = 0
    gold_count = 0
    errors = []

    for idx, item in enumerate(evaluations):
        if not isinstance(item, dict):
            errors.append(f"Item #{idx} không phải dict.")
            continue

        kw = str(item.get("keyword", "") or "").strip().lower()
        if not kw:
            errors.append(f"Item #{idx} thiếu trường keyword.")
            continue

        # Tự động tra ngược metadata gốc từ pending_ai_queue để tránh mất topic/session_id
        orig_meta = _retry_db_op(database.get_pending_ai_metadata, kw) or {}

        score = _parse_score(item.get("opportunity_score", 0.0))

        intent = str(item.get("search_intent", "COMMERCIAL") or "COMMERCIAL").upper().strip()
        if intent not in ("TRANSACTIONAL", "COMMERCIAL", "INFORMATIONAL"):
            intent = "COMMERCIAL"

        comp = str(item.get("competition_level", "LOW") or "LOW").upper().strip()
        if comp not in ("LOW", "MEDIUM", "HIGH"):
            comp = "MEDIUM"

        vol = _parse_int(item.get("search_volume"), 0)
        if vol <= 0:
            vol = _parse_int(orig_meta.get("search_volume"), 1000)

        session_id = str(item.get("session_id") or orig_meta.get("session_id") or "").strip()
        topic = str(item.get("topic") or orig_meta.get("topic") or "").strip()
        serp_snippets = item.get("serp_snippets") or orig_meta.get("serp_snippets") or []

        record = {
            "keyword": kw,
            "search_volume": vol,
            "competition_level": comp,
            "is_product_to_sell": bool(item.get("is_product_to_sell", score >= 5.0)),
            "entity_name": str(item.get("entity_name") or kw.title()).strip(),
            "ai_summary": str(item.get("ai_summary") or "").strip(),
            "opportunity_score": score,
            "search_intent": intent,
            "category": str(item.get("category") or topic or "Sản phẩm ngách").strip(),
            "serp_snippets": serp_snippets,
            "session_id": session_id,
            "topic": topic,
            "status": "analyzed",
        }

        try:
            _retry_db_op(database.save_product_opportunity, record)
            _retry_db_op(database.mark_pending_ai_done, kw)
            saved_count += 1
            if score >= 7.0:
                gold_count += 1
        except Exception as exc:
            errors.append(f"Lỗi lưu '{kw}': {exc}")

    remaining = _retry_db_op(database.get_pending_ai_count)
    _audit_logger.info("TOOL hunter_submit_evaluations | saved=%d gold=%d errors=%d remaining=%d", saved_count, gold_count, len(errors), remaining)

    return {
        "success": True,
        "saved_count": saved_count,
        "gold_opportunities_added": gold_count,
        "remaining_pending_queue": remaining,
        "errors": errors,
    }


@mcp_server.tool()
def hunter_query_gold_vault(
    min_score: float = 6.0,
    limit: int = 30,
    session_id: str = "",
    search_query: str = "",
    search_intent: str = "",
) -> dict[str, Any]:
    """Tra cứu sâu Kho Vàng (product_opportunities) theo ngưỡng điểm, đợt quét (session_id), từ khóa tìm kiếm hoặc ý định (TRANSACTIONAL/COMMERCIAL/INFORMATIONAL) để đối đáp chính xác với người dùng."""
    safe_limit = max(1, min(_parse_int(limit, 30), 100))
    sid = session_id.strip() if session_id and session_id.strip() != "all" else None
    rows = _retry_db_op(
        database.get_top_opportunities,
        min_score=_parse_score(min_score),
        limit=safe_limit,
        session_id=sid,
        search_query=search_query.strip(),
        search_intent=search_intent.strip().upper(),
    )

    results = []
    for r in rows:
        results.append({
            "keyword": r.get("keyword"),
            "entity_name": r.get("entity_name"),
            "opportunity_score": r.get("opportunity_score"),
            "search_volume": r.get("search_volume"),
            "search_intent": r.get("search_intent"),
            "competition_level": r.get("competition_level"),
            "category": r.get("category"),
            "topic": r.get("topic"),
            "session_id": r.get("session_id"),
            "ai_summary": r.get("ai_summary"),
            "created_at": r.get("created_at"),
        })

    _audit_logger.info("TOOL hunter_query_gold_vault | matched=%d min_score=%s", len(results), min_score)

    return {
        "total_matched": len(results),
        "filters": {
            "min_score": min_score,
            "session_id": sid or "all",
            "search_query": search_query,
            "search_intent": search_intent,
        },
        "opportunities": results,
    }


@mcp_server.tool()
def hunter_trigger_niche_harvest(
    seed_keyword: str,
    location: str = "Vietnam",
    target_count: int = 100,
    ai_limit: int = 20,
    custom_topic_name: str = "",
) -> dict[str, Any]:
    """Ra lệnh cho máy chủ chạy nền Pipeline đào sâu từ khóa ngách (Serper Organic + Related + Google Suggest Matrix A-Z) cho một từ khóa hạt giống và đẩy kết quả vào hàng đợi chờ AI phân tích.
    Tự động chặn trùng seed đang chạy và giới hạn tối đa 2 luồng cào song song để tránh bị Google/Serper giới hạn IP."""
    clean_seed = (seed_keyword or "").strip()
    if not clean_seed:
        return {"success": False, "error": "seed_keyword không được để trống."}

    with _harvest_lock:
        running_jobs = [j for j in _active_harvest_jobs.values() if j.get("status") == "running"]

        # Chống spam trùng cùng 1 từ khóa hạt giống đang cào
        for j in running_jobs:
            if j.get("seed_keyword", "").lower() == clean_seed.lower():
                return {
                    "success": False,
                    "reason": "duplicate_running",
                    "existing_session_id": j["session_id"],
                    "message": f"Từ khóa '{clean_seed}' hiện đang được cào ở phiên {j['session_id']}. Vui lòng đợi hoàn tất.",
                }

        # Giới hạn tối đa 2 luồng cào đồng thời để bảo vệ IP / Quota Serper
        if len(running_jobs) >= MAX_CONCURRENT_HARVESTS:
            return {
                "success": False,
                "reason": "concurrency_limit",
                "running_jobs": [j["session_id"] for j in running_jobs],
                "message": f"Hệ thống đang chạy tối đa {MAX_CONCURRENT_HARVESTS} luồng cào song song. Vui lòng đợi 15-30 giây rồi thử lại.",
            }

        session_id = datetime.datetime.now().strftime("mcp_%Y%m%d_%H%M%S")
        safe_target = max(20, min(_parse_int(target_count, 100), 300))
        safe_ai_limit = max(5, min(_parse_int(ai_limit, 20), 60))

        job_info: dict[str, Any] = {
            "session_id": session_id,
            "seed_keyword": clean_seed,
            "location": location,
            "status": "running",
            "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        _active_harvest_jobs[session_id] = job_info

    _audit_logger.info("TOOL hunter_trigger_niche_harvest | session=%s seed='%s' target=%d", session_id, clean_seed, safe_target)

    def _worker():
        try:
            res = run_deep_keyword_pipeline(
                seed_keyword=clean_seed,
                location=location,
                time_range="",
                target_count=safe_target,
                ai_limit=safe_ai_limit,
                traffic_priority="all",
                session_id=session_id,
                custom_topic_name=custom_topic_name.strip(),
            )
            with _harvest_lock:
                job_info["status"] = "completed"
                job_info["result"] = res
                job_info["finished_at"] = datetime.datetime.now().isoformat(timespec="seconds")
            _audit_logger.info("HARVEST DONE | session=%s seed='%s'", session_id, clean_seed)
        except Exception as exc:
            with _harvest_lock:
                job_info["status"] = "failed"
                job_info["error"] = str(exc)
                job_info["finished_at"] = datetime.datetime.now().isoformat(timespec="seconds")
            _audit_logger.error("HARVEST FAILED | session=%s error=%s", session_id, exc)

    threading.Thread(target=_worker, daemon=True).start()

    return {
        "success": True,
        "session_id": session_id,
        "message": f"Đã kích hoạt cào ngách cho '{clean_seed}' (Mục tiêu ~{safe_target} từ, đẩy tối đa {safe_ai_limit} từ vào hàng đợi).",
        "next_step_hint": "Đợi 15-30 giây rồi gọi hunter_get_system_overview() hoặc hunter_fetch_pending_batch(session_id=...) để lấy từ khóa vừa cào và chấm điểm.",
    }


@mcp_server.tool()
def hunter_manage_topics(
    action: str = "list",
    topic_id: str = "",
    name: str = "",
    description: str = "",
    seed_keywords: str = "",
    filter_keywords: str = "",
    ai_role_prompt: str = "",
) -> dict[str, Any]:
    """Quản lý danh mục Ngành hàng / Chủ đề nghiên cứu từ xa. Hỗ trợ action: 'list', 'create', 'update', 'delete'."""
    act = (action or "list").strip().lower()
    _audit_logger.info("TOOL hunter_manage_topics | action=%s name='%s'", act, name)

    if act == "list":
        topics = _retry_db_op(database.get_research_topics)
        return {"success": True, "count": len(topics), "topics": topics}

    if act == "create":
        if not name.strip():
            return {"success": False, "error": "Cần cung cấp 'name' khi tạo chủ đề mới."}
        created = _retry_db_op(
            database.create_research_topic,
            name=name.strip(),
            description=description.strip(),
            seed_keywords=seed_keywords.strip(),
            filter_keywords=filter_keywords.strip(),
            ai_role_prompt=ai_role_prompt.strip(),
        )
        return {"success": True, "action": "create", "topic": created}

    if act == "update":
        if not topic_id.strip() or not name.strip():
            return {"success": False, "error": "Cần cung cấp 'topic_id' và 'name' khi cập nhật."}
        ok = _retry_db_op(
            database.update_research_topic,
            topic_id=topic_id.strip(),
            name=name.strip(),
            description=description.strip(),
            seed_keywords=seed_keywords.strip(),
            filter_keywords=filter_keywords.strip(),
            ai_role_prompt=ai_role_prompt.strip(),
        )
        return {"success": ok, "action": "update", "topic_id": topic_id}

    if act == "delete":
        if not topic_id.strip():
            return {"success": False, "error": "Cần cung cấp 'topic_id' khi xóa."}
        ok, msg = _retry_db_op(database.delete_research_topic, topic_id.strip())
        return {"success": ok, "action": "delete", "message": msg}

    return {"success": False, "error": f"Action '{act}' không hợp lệ. Chỉ hỗ trợ: list, create, update, delete."}


@mcp_server.tool()
def hunter_audit_reviews(
    product_name: str,
    raw_reviews: str,
    product_url: str = "",
    is_mall: bool = False,
    shop_age_months: int = 12,
) -> dict[str, Any]:
    """Chạy module Soi Review (Shopee & TikTok Shop): tách lời chê thật 1-3★ (loại trừ lỗi giao hàng), gắn cờ 5★ bất thường (đổi quà, lấy xu, trùng lặp, dồn dập), tính Điểm Tin Cậy 0-100 và lưu vào SQLite `review_audits`."""
    res = audit_reviews(
        product_name=product_name,
        raw_reviews=raw_reviews,
        product_url=product_url,
        is_mall=bool(is_mall),
        shop_age_months=_parse_int(shop_age_months, 12),
    )
    if not res.get("success"):
        return res

    audit_id = _retry_db_op(database.save_review_audit, res)
    res["audit_id"] = audit_id
    _audit_logger.info("TOOL hunter_audit_reviews | id=%d product='%s' score=%s", audit_id, product_name, res.get("trust_score"))
    return res


@mcp_server.tool()
def hunter_query_review_audits(
    limit: int = 15,
    search: str = "",
    audit_id: int = 0,
    save_ai_notes: str = "",
) -> dict[str, Any]:
    """Đọc lịch sử Soi Review (bao gồm điểm tin cậy, các lỗi sản phẩm 1-3★ và trích dẫn bằng chứng gốc) để phân tích nỗi đau khách hàng đối thủ. Có thể truyền `audit_id` + `save_ai_notes` để lưu nhận định AI vào SQLite."""
    if audit_id and int(audit_id) > 0 and save_ai_notes.strip():
        ok = _retry_db_op(database.update_review_audit_ai_notes, int(audit_id), save_ai_notes.strip())
        _audit_logger.info("TOOL hunter_query_review_audits | updated_ai_notes id=%d ok=%s", int(audit_id), ok)
        return {"success": ok, "audit_id": int(audit_id), "message": "Đã lưu phân tích nỗi đau AI vào bản Soi Review."}

    safe_limit = max(1, min(_parse_int(limit, 15), 50))
    audits = _retry_db_op(database.get_review_audits, limit=safe_limit, search=search.strip(), audit_id=_parse_int(audit_id, 0))
    return {"success": True, "count": len(audits), "audits": audits}


@mcp_server.tool()
def hunter_submit_review_strategy(
    audit_id: int,
    verdict: str,
    verdict_score: float,
    verdict_reason: str,
    strengths: list[str],
    improvements: list[str],
    copy_angle: str = "",
) -> dict[str, Any]:
    """Lưu kết quả phân tích chiến lược sản phẩm từ AI (Điểm mạnh từ lời khen thật, Cần khắc phục từ lời chê thật, và Đề xuất NÊN LÀM / CÂN NHẮC / KHÔNG NÊN LÀM) vào SQLite để hiển thị trên Tab Soi Review."""
    v_clean = (verdict or "CÂN NHẮC").strip().upper()
    if "KHÔNG" in v_clean:
        v_clean = "KHÔNG NÊN LÀM"
    elif "NÊN" in v_clean:
        v_clean = "NÊN LÀM"
    else:
        v_clean = "CÂN NHẮC"

    strategy = {
        "verdict": v_clean,
        "verdict_score": _parse_score(verdict_score),
        "verdict_reason": str(verdict_reason or "").strip(),
        "strengths": [str(s).strip() for s in (strengths or []) if str(s).strip()][:6],
        "improvements": [str(s).strip() for s in (improvements or []) if str(s).strip()][:6],
        "copy_angle": str(copy_angle or "").strip(),
        "analyzed_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    ok = _retry_db_op(database.save_review_ai_strategy, int(audit_id), strategy)
    _audit_logger.info("TOOL hunter_submit_review_strategy | id=%d verdict=%s score=%s ok=%s", int(audit_id), v_clean, strategy["verdict_score"], ok)
    return {"success": ok, "audit_id": int(audit_id), "strategy": strategy}


@mcp_server.tool()
def hunter_trigger_thuocsi_batch(
    batch_size: int = 20,
    use_serper: bool = False,
) -> dict[str, Any]:
    """Ra lệnh trực tiếp cho máy chủ bốc thêm `batch_size` sản phẩm MỚI (không trùng SKU & tên SP) từ danh mục Thực Phẩm Chức Năng Thuốc Sỉ (`tag=VDCL`), tự động đăng nhập lại nếu hết phiên, quét Google Suggest 4 luồng và lưu vào SQLite. Trả về ngay danh sách SP vừa bốc để AI thẩm định và gọi `hunter_submit_thuocsi_verdicts`."""
    from pipeline.thuocsi_researcher import run_thuocsi_batch_research

    safe_batch = max(1, min(_parse_int(batch_size, 20), 50))
    _audit_logger.info("TOOL hunter_trigger_thuocsi_batch | batch_size=%d use_serper=%s", safe_batch, bool(use_serper))

    res = run_thuocsi_batch_research(
        category_url="https://thuocsi.vn/products?tag=VDCL",
        batch_size=safe_batch,
        use_serper=bool(use_serper),
    )
    if not res.get("success"):
        return res

    # Trả kèm luôn các sản phẩm chưa được AI duyệt để IDE phân tích ngay lập tức
    unreviewed = _retry_db_op(
        database.get_thuocsi_products,
        category_tag="VDCL",
        limit=safe_batch,
        only_unreviewed=True,
        sort_by="newest",
    )
    res["unreviewed_items"] = unreviewed
    res["next_step_hint"] = "Đánh giá các sản phẩm trong unreviewed_items và gọi hunter_submit_thuocsi_verdicts() để lưu kết luận về Web."
    return res


@mcp_server.tool()
def hunter_query_thuocsi_products(
    category_tag: str = "VDCL",
    verdict: str = "",
    search: str = "",
    limit: int = 30,
    only_unreviewed: bool = False,
) -> dict[str, Any]:
    """Đọc danh sách sản phẩm Thuốc Sỉ (Thuocsi.vn) đã bốc kèm tên gốc, SKU, nhà cung cấp, từ khóa nghiên cứu và gợi ý Google để AI thẩm định sâu xem nên đăng bán sản phẩm nào."""
    items = _retry_db_op(
        database.get_thuocsi_products,
        category_tag=category_tag,
        verdict=verdict,
        search=search,
        limit=max(1, min(_parse_int(limit, 30), 100)),
        only_unreviewed=bool(only_unreviewed),
    )
    stats = _retry_db_op(database.get_thuocsi_stats, category_tag=category_tag)
    return {"success": True, "stats": stats, "count": len(items), "items": items}


@mcp_server.tool()
def hunter_submit_thuocsi_verdicts(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Lưu kết luận thẩm định AI cho danh sách sản phẩm Thuốc Sỉ về SQLite.
    Mỗi phần tử cần có: sku (str), verdict ('NÊN BÁN' | 'CÂN NHẮC' | 'BỎ QUA'), demand_score (float 1-10), reason (str)."""
    if not items or not isinstance(items, list):
        return {"success": False, "error": "Danh sách items rỗng."}
    updated = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        sku = str(it.get("sku") or "").strip()
        if not sku:
            continue
        v = str(it.get("verdict") or "CÂN NHẮC").strip().upper()
        if "NÊN" in v:
            v = "NÊN BÁN"
        elif "BỎ" in v or "KHÔNG" in v:
            v = "BỎ QUA"
        else:
            v = "CÂN NHẮC"
        score = _parse_score(it.get("demand_score", 5.0))
        reason = str(it.get("reason") or "").strip()
        if _retry_db_op(database.update_thuocsi_ai_verdict, sku, v, score, reason):
            updated += 1
    _audit_logger.info("TOOL hunter_submit_thuocsi_verdicts | updated=%d", updated)
    return {"success": True, "updated_count": updated}


# ==============================================================================
# MCP RESOURCES (DỮ LIỆU NGỮ CẢNH ĐỌC SÂU)
# ==============================================================================

@mcp_server.resource("hunter://system/status")
def resource_system_status() -> str:
    """Trạng thái realtime của hệ thống Keyword Hunter và số liệu SQLite."""
    return json.dumps(hunter_get_system_overview(), ensure_ascii=False, indent=2)


@mcp_server.resource("hunter://knowledge/scoring_rubric")
def resource_scoring_rubric() -> str:
    """Bộ tiêu chuẩn thẩm định từ khóa và hướng dẫn nghiệp vụ của Keyword Hunter."""
    return SCORING_RUBRIC_TEXT


# ==============================================================================
# MCP PROMPTS (WORKFLOW ĐÀO TẠO SẴN)
# ==============================================================================

@mcp_server.prompt()
def analyze_pending_queue(limit: int = 20) -> str:
    """Quy trình chuẩn để kéo từ khóa đang chờ trong hàng đợi, thẩm định và ghi vào Kho Vàng."""
    return (
        f"Hãy gọi công cụ `hunter_fetch_pending_batch(limit={limit})` để lấy toàn bộ từ khóa đang chờ. "
        "Đánh giá từng từ khóa theo thang điểm 1.0-10.0, phân loại ý định (TRANSACTIONAL/COMMERCIAL/INFORMATIONAL), "
        "đặt tên sản phẩm chuẩn hóa (entity_name) và viết nhận định kinh doanh sắc bén (ai_summary). "
        "Sau đó gọi `hunter_submit_evaluations()` để lưu vào SQLite và báo cáo Top 5 Cơ hội Vàng điểm cao nhất."
    )


@mcp_server.prompt()
def discover_niche_industry(industry_name: str, location: str = "Vietnam") -> str:
    """Quy trình Hybrid 2 bước: AI sinh hạt giống ngách chuyên sâu -> gọi máy chủ cào A-Z."""
    return (
        f"Tôi muốn khai phá ngách chuyên môn cho ngành: '{industry_name}' tại '{location}'. "
        "Bước 1: Liệt kê 15 từ khóa neo định dạng / hoạt chất / thương hiệu ngách mà người ngoài ngành ít biết. "
        "Bước 2: Chọn 2 từ khóa hạt giống mạnh nhất và gọi `hunter_trigger_niche_harvest()` để máy chủ tự động cào A-Z. "
        "Bước 3: Lưu chủ đề này vào hệ thống bằng `hunter_manage_topics(action='create', ...)` nếu chưa tồn tại."
    )


def create_streamable_http_app():
    """Tạo Starlette ASGI app cho Streamable HTTP MCP (chuẩn Antigravity / MCP 2025-03-26)."""
    return mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        host="0.0.0.0",
        stateless_http=True,
    )


if __name__ == "__main__":
    # Cho phép chạy độc lập qua stdio nếu kết nối cục bộ dạng command
    mcp_server.run(transport="stdio")
