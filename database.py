import time
import sqlite3
import json
import csv
import re
import datetime
from pathlib import Path
from config import DATABASE_PATH, BASE_DIR

def get_connection():
    conn = sqlite3.connect(DATABASE_PATH, timeout=30.0)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    except Exception:
        pass
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # Bảng 1: Lưu trữ từ khóa thô thu thập được từ các nguồn (Google Suggest, Scraper...)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS raw_keywords (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT UNIQUE NOT NULL,
        seed_term TEXT,
        source TEXT DEFAULT 'google_suggest',
        session_id TEXT,
        topic TEXT,
        is_filtered INTEGER DEFAULT 0,
        filter_reason TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    
    # Bảng 2: product_opportunities - Lưu trữ cơ hội sản phẩm sau khi AI Gemini phân tích
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS product_opportunities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT UNIQUE NOT NULL,
        search_volume INTEGER DEFAULT 1000,
        competition_level TEXT DEFAULT 'LOW',
        is_product_to_sell INTEGER DEFAULT 1,
        entity_name TEXT,
        ai_summary TEXT,
        opportunity_score REAL DEFAULT 0.0,
        search_intent TEXT DEFAULT 'COMMERCIAL',
        category TEXT DEFAULT 'Da cơ thể & Da liễu',
        serp_snippets TEXT,
        session_id TEXT,
        topic TEXT,
        status TEXT DEFAULT 'analyzed',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    
    # Migration an toàn nếu bảng cũ chưa có cột session_id, topic
    try:
        cursor.execute("PRAGMA table_info(raw_keywords)")
        raw_cols = [c[1] for c in cursor.fetchall()]
        if "session_id" not in raw_cols:
            cursor.execute("ALTER TABLE raw_keywords ADD COLUMN session_id TEXT;")
        if "topic" not in raw_cols:
            cursor.execute("ALTER TABLE raw_keywords ADD COLUMN topic TEXT;")
        if "search_volume" not in raw_cols:
            cursor.execute("ALTER TABLE raw_keywords ADD COLUMN search_volume INTEGER DEFAULT 0;")
            
        cursor.execute("PRAGMA table_info(product_opportunities)")
        opp_cols = [c[1] for c in cursor.fetchall()]
        if "session_id" not in opp_cols:
            cursor.execute("ALTER TABLE product_opportunities ADD COLUMN session_id TEXT;")
        if "topic" not in opp_cols:
            cursor.execute("ALTER TABLE product_opportunities ADD COLUMN topic TEXT;")
        if "search_volume" not in opp_cols:
            cursor.execute("ALTER TABLE product_opportunities ADD COLUMN search_volume INTEGER DEFAULT 1000;")
    except Exception:
        pass
    
    # Index để truy vấn siêu nhanh
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_raw_keyword ON raw_keywords(keyword);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_raw_session ON raw_keywords(session_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_raw_filtered ON raw_keywords(is_filtered);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_score ON product_opportunities(opportunity_score DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_session ON product_opportunities(session_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_keyword ON product_opportunities(keyword);")
    
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS pending_ai_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT UNIQUE NOT NULL,
        seed_term TEXT DEFAULT '',
        search_volume INTEGER DEFAULT 0,
        serp_snippets TEXT DEFAULT '[]',
        topic_mode TEXT DEFAULT 'topic_1',
        topic TEXT DEFAULT '',
        session_id TEXT DEFAULT '',
        location_name TEXT DEFAULT '',
        status TEXT DEFAULT 'pending',
        claimed_at TIMESTAMP DEFAULT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_pending_status ON pending_ai_queue(status);")
    # Migration an toàn cho DB cũ chưa có cột claimed_at
    cursor.execute("PRAGMA table_info(pending_ai_queue);")
    pending_cols = {row[1] for row in cursor.fetchall()}
    if "claimed_at" not in pending_cols:
        cursor.execute("ALTER TABLE pending_ai_queue ADD COLUMN claimed_at TIMESTAMP DEFAULT NULL;")

        # Bảng 3: research_topics - Quản lý danh mục ngành hàng / chủ đề nghiên cứu (Admin có thể Thêm, Sửa, Xóa)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS research_topics (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        seed_keywords TEXT DEFAULT '',
        filter_keywords TEXT DEFAULT '',
        ai_role_prompt TEXT DEFAULT '',
        is_default INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Nạp 2 chủ đề mặc định khóa cứng nếu chưa có
    cursor.execute("SELECT COUNT(*) FROM research_topics WHERE id = 'topic_1';")
    if cursor.fetchone()[0] == 0:
        cursor.execute("""
            INSERT INTO research_topics (id, name, description, seed_keywords, filter_keywords, is_default)
            VALUES (?, ?, ?, ?, ?, 1);
        """, (
            "topic_1",
            "Da Liễu & Dược Mỹ Phẩm",
            "Da cơ thể, Mỹ phẩm, Thuốc da liễu",
            "viêm nang lông, mụn lưng, thâm mông, thâm nách, rạn da body, da rắn vảy cá, dày sừng nang lông, ngứa da cơ thể, viêm da cơ địa, chàm da, vảy nến, nấm da, hắc lào, lang ben, nứt nẻ gót chân, serum trị mụn lưng, kem trị viêm nang lông, dung dịch peel da body, peel da trị mụn, sữa tắm trị viêm nang lông, kem body urea, serum b5 phục hồi, gel chấm mụn, kem trị rạn da sau sinh, kem làm mờ thâm nách, thuốc bôi viêm nang lông, thuốc trị nấm da, kem bôi vảy nến, thuốc đặc trị chàm, kem phục hồi da không corticoid",
            "da, body, cơ thể, lưng, mông, nách, bẹn, ngực, bắp tay, nang lông, viêm nang lông, dày sừng, rạn da, vảy cá, da rắn, khô ráp, nứt nẻ, gót chân, cùi chỏ, đầu gối, thâm mông, thâm nách, chàm, eczema, vảy nến, nấm da, hắc lào, lang ben, viêm da, ngứa, mỹ phẩm, dược mỹ phẩm, kem, serum, gel, lotion, dung dịch, peel, tẩy da chết, sữa tắm, tinh chất, chấm mụn, dưỡng trắng, phục hồi, dưỡng ẩm, chống nắng, urea, bha, aha, salicylic, b5, niacinamide, retinol, arbutin, tca, glycolic, thuốc, da liễu, thuốc bôi, thuốc trị, đặc trị, kháng viêm, kháng nấm, kem bôi, tuýp bôi, bác sĩ da liễu, kê đơn, không corticoid"
        ))

    cursor.execute("SELECT COUNT(*) FROM research_topics WHERE id = 'topic_2';")
    if cursor.fetchone()[0] == 0:
        cursor.execute("""
            INSERT INTO research_topics (id, name, description, seed_keywords, filter_keywords, is_default)
            VALUES (?, ?, ?, ?, ?, 1);
        """, (
            "topic_2",
            "Đồ Điện Tử Gia Dụng",
            "Thiết bị gia đình, đồ điện thông minh, nhà bếp",
            "nồi chiên không dầu, nồi cơm điện cao tần, máy ép chậm, máy làm sữa hạt, máy xay sinh tố đa năng, lò vi sóng có nướng, bếp từ đơn, bếp từ đôi, nồi áp suất điện, nồi nấu chậm, máy rửa bát mini, ấm siêu tốc thủy tinh, nồi lẩu nướng đa năng, máy hút chân không thực phẩm, robot hút bụi lau nhà, máy hút bụi cầm tay, máy lọc không khí bù ẩm, máy hút ẩm gia đình, bàn ủi hơi nước cầm tay, máy sấy quần áo thông minh, quạt tích điện mini, quạt không cánh, máy tạo độ ẩm phun sương, máy sưởi dầu gốm ceramic, máy sấy tóc ion âm, máy cạo râu điện, bàn chải điện sóng âm, máy tăm nước cầm tay, máy massage cổ vai gáy, máy tiệt trùng sấy khô",
            "nồi, chiên, không dầu, cơm điện, cao tần, áp suất, nấu chậm, nấu cháo, máy ép, ép chậm, sữa hạt, máy xay, sinh tố, lò vi sóng, lò nướng, bếp từ, bếp hồng ngoại, máy rửa bát, ấm siêu tốc, bình thủy điện, nồi lẩu, lẩu nướng, robot, hút bụi, lau nhà, máy lọc, không khí, lọc nước, hút ẩm, tạo ẩm, hút chân không, bàn ủi, hơi nước, bàn là, máy sấy, quần áo, quạt, tích điện, không cánh, máy sưởi, sưởi dầu, máy sấy tóc, ion âm, cạo râu, bàn chải điện, tăm nước, massage, cổ vai gáy, tiệt trùng, thiết bị gia dụng, đồ gia dụng, gia dụng, điện gia dụng, điện tử, thông minh"
        ))

    # Bảng 4: review_audits - Lưu lịch sử Soi Review Shopee & TikTok Shop (Điểm Tin Cậy 0-100 + Bằng chứng gốc)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS review_audits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_name TEXT NOT NULL,
        product_url TEXT DEFAULT '',
        platform TEXT DEFAULT 'Shopee',
        trust_score INTEGER DEFAULT 0,
        tier TEXT DEFAULT 'yellow',
        tier_label TEXT DEFAULT '',
        total_reviews INTEGER DEFAULT 0,
        real_defect_count INTEGER DEFAULT 0,
        severe_count INTEGER DEFAULT 0,
        shipping_count INTEGER DEFAULT 0,
        flagged_5star_count INTEGER DEFAULT 0,
        components_json TEXT DEFAULT '{}',
        reasons_json TEXT DEFAULT '[]',
        evidence_json TEXT DEFAULT '{}',
        applied_caps_json TEXT DEFAULT '[]',
        ai_notes TEXT DEFAULT '',
        ai_strategy_json TEXT DEFAULT '{}',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_review_audits_created ON review_audits(created_at DESC);")
    cursor.execute("PRAGMA table_info(review_audits);")
    rev_cols = {row[1] for row in cursor.fetchall()}
    if "ai_strategy_json" not in rev_cols:
        cursor.execute("ALTER TABLE review_audits ADD COLUMN ai_strategy_json TEXT DEFAULT '{}';")

    # Bảng 5: thuocsi_products - Nghiên cứu từ khóa sản phẩm Thuocsi.vn (chống trùng tuyệt đối theo SKU)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS thuocsi_products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sku TEXT UNIQUE NOT NULL,
        product_id INTEGER DEFAULT 0,
        original_name TEXT NOT NULL,
        slug TEXT DEFAULT '',
        product_url TEXT DEFAULT '',
        seller_name TEXT DEFAULT '',
        image_url TEXT DEFAULT '',
        category_tag TEXT DEFAULT 'VDCL',
        page_number INTEGER DEFAULT 1,
        search_keyword TEXT DEFAULT '',
        suggest_count INTEGER DEFAULT 0,
        commercial_suggest_count INTEGER DEFAULT 0,
        suggest_samples_json TEXT DEFAULT '[]',
        serp_count INTEGER DEFAULT 0,
        serp_snippets_json TEXT DEFAULT '[]',
        demand_score REAL DEFAULT 0.0,
        verdict TEXT DEFAULT 'CÂN NHẮC',
        reason TEXT DEFAULT '',
        ai_verdict_done INTEGER DEFAULT 0,
        is_selected INTEGER DEFAULT 0,
        stock_status TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_thuocsi_cat ON thuocsi_products(category_tag);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_thuocsi_verdict ON thuocsi_products(verdict);")
    cursor.execute("PRAGMA table_info(thuocsi_products);")
    ts_cols = {row[1] for row in cursor.fetchall()}
    if "is_selected" not in ts_cols:
        cursor.execute("ALTER TABLE thuocsi_products ADD COLUMN is_selected INTEGER DEFAULT 0;")
    if "stock_status" not in ts_cols:
        cursor.execute("ALTER TABLE thuocsi_products ADD COLUMN stock_status TEXT DEFAULT '';")

    conn.commit()
    conn.close()

def save_raw_keywords(keyword_list, seed_term="", source="google_suggest", session_id="", topic="", default_volume=0):
    """Lưu từ khóa thô, nếu từ khóa đã tồn tại thì cập nhật session_id, topic và search_volume nếu có."""
    conn = get_connection()
    cursor = conn.cursor()
    inserted_count = 0
    for item in keyword_list:
        if isinstance(item, dict):
            kw = item.get("keyword", "")
            vol = int(item.get("search_volume") or default_volume or 0)
        else:
            kw = str(item)
            vol = int(default_volume or 0)

        kw_clean = kw.strip().lower()
        if not kw_clean:
            continue
        try:
            cursor.execute("""
                INSERT INTO raw_keywords (keyword, seed_term, source, session_id, topic, search_volume)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(keyword) DO UPDATE SET
                    session_id = excluded.session_id,
                    topic = excluded.topic,
                    search_volume = CASE WHEN excluded.search_volume > 0 THEN excluded.search_volume ELSE raw_keywords.search_volume END
            """, (kw_clean, seed_term, source, session_id, topic, vol))
            if cursor.rowcount > 0:
                inserted_count += 1
        except Exception:
            pass
    conn.commit()
    conn.close()
    return inserted_count

def mark_keyword_filtered(keyword, reason):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE raw_keywords SET is_filtered = 1, filter_reason = ? WHERE keyword = ?",
        (reason, keyword.lower().strip())
    )
    conn.commit()
    conn.close()

def get_unfiltered_raw_keywords(limit=50, session_id=""):
    """Lấy danh sách từ khóa chưa qua Tầng 3 đa dạng mọi nhóm sản phẩm (Round-Robin, không dồn cục vào 1 hạt giống)."""
    conn = get_connection()
    cursor = conn.cursor()
    
    if session_id:
        cursor.execute("""
            SELECT r.id, r.keyword, r.seed_term, r.session_id, r.topic, COALESCE(r.search_volume, 0) as search_volume
            FROM raw_keywords r
            LEFT JOIN product_opportunities p ON r.keyword = p.keyword AND p.session_id = ?
            WHERE r.is_filtered = 0 AND r.session_id = ? AND (p.id IS NULL OR p.opportunity_score = 0)
            ORDER BY RANDOM()
        """, (session_id, session_id))
    else:
        cursor.execute("""
            SELECT r.id, r.keyword, r.seed_term, r.session_id, r.topic, COALESCE(r.search_volume, 0) as search_volume
            FROM raw_keywords r
            LEFT JOIN product_opportunities p ON r.keyword = p.keyword
            WHERE r.is_filtered = 0 AND p.id IS NULL
            ORDER BY RANDOM()
        """)
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return []

    # Phân bổ Round-Robin theo từng seed_term để mỗi ngành hàng/sản phẩm đều có đại diện
    from collections import defaultdict
    groups = defaultdict(list)
    for r in rows:
        s_term = r["seed_term"] or "general"
        groups[s_term].append(dict(r))

    selected = []
    while len(selected) < limit and any(groups.values()):
        for s_term in list(groups.keys()):
            if groups[s_term]:
                selected.append(groups[s_term].pop(0))
                if len(selected) >= limit:
                    break
            else:
                del groups[s_term]

    return selected

def save_product_opportunity(data: dict):
    kw = (data.get("keyword", "") or "").lower().strip()
    if not kw:
        return
    conn = get_connection()
    cursor = conn.cursor()
    vol = int(data.get("search_volume") or 0)
    cursor.execute("""
        INSERT OR REPLACE INTO product_opportunities (
            keyword,
            search_volume,
            competition_level,
            is_product_to_sell,
            entity_name,
            ai_summary,
            opportunity_score,
            search_intent,
            category,
            serp_snippets,
            session_id,
            topic,
            status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        kw,
        vol if vol > 0 else 1000,
        data.get("competition_level", "LOW"),
        1 if data.get("is_product_to_sell", True) else 0,
        data.get("entity_name", ""),
        data.get("ai_summary", ""),
        float(data.get("opportunity_score", 0.0)),
        data.get("search_intent", "COMMERCIAL"),
        data.get("category", "Da cơ thể & Da liễu"),
        json.dumps(data.get("serp_snippets", []), ensure_ascii=False),
        data.get("session_id", ""),
        data.get("topic", ""),
        data.get("status", "analyzed")
    ))
    conn.commit()
    conn.close()

def get_all_topics():
    """Lấy danh sách tất cả các chủ đề / đợt quét đã từng thực hiện."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            COALESCE(session_id, 'legacy') as session_id,
            COALESCE(NULLIF(topic, ''), 'Mặc định (Chung)') as topic_name,
            COUNT(*) as total_items,
            SUM(CASE WHEN opportunity_score >= 7.0 THEN 1 ELSE 0 END) as gems_count,
            MAX(created_at) as last_updated
        FROM product_opportunities
        GROUP BY COALESCE(session_id, 'legacy')
        ORDER BY last_updated DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def delete_session(session_id: str):
    """Xóa toàn bộ từ khóa và cơ hội thuộc về một đợt quét cụ thể."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM product_opportunities WHERE session_id = ?;", (session_id,))
    cursor.execute("DELETE FROM raw_keywords WHERE session_id = ?;", (session_id,))
    conn.commit()
    conn.close()
    return True

def rename_topic(session_id: str, new_name: str) -> bool:
    """Đổi tên hiển thị của một chủ đề/đợt quét trong SQLite."""
    if not session_id or not new_name.strip():
        return False
    clean_name = new_name.strip()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE product_opportunities SET topic = ? WHERE session_id = ?;", (clean_name, session_id))
    cursor.execute("UPDATE raw_keywords SET topic = ? WHERE session_id = ?;", (clean_name, session_id))
    conn.commit()
    conn.close()
    return True

def get_top_opportunities(min_score=6.0, limit=50, session_id=None, search_query="", search_intent=""):
    """Lấy danh sách cơ hội, lọc chính xác theo session_id, từ khóa tìm kiếm và ý định tìm kiếm."""
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT keyword, search_volume, entity_name, opportunity_score, search_intent, category, ai_summary, is_product_to_sell, session_id, topic, created_at
        FROM product_opportunities
        WHERE opportunity_score >= ?
    """
    params = [min_score]
    if session_id and session_id != "all":
        query += " AND session_id = ?"
        params.append(session_id)
    if search_intent and search_intent != "all":
        query += " AND UPPER(search_intent) = ?"
        params.append(search_intent.upper())
    if search_query:
        query += " AND (keyword LIKE ? OR entity_name LIKE ? OR ai_summary LIKE ?)"
        term = f"%{search_query}%"
        params.extend([term, term, term])
    query += " ORDER BY opportunity_score DESC LIMIT ?"
    params.append(limit)
    
    cursor.execute(query, tuple(params))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_stats(session_id=None):
    """Lấy thống kê. Nếu có session_id thì thống kê riêng cho session đó, ngược lại toàn cục."""
    conn = get_connection()
    cursor = conn.cursor()
    if session_id and session_id != "all":
        cursor.execute("SELECT COUNT(*) FROM raw_keywords WHERE session_id = ?", (session_id,))
        total_raw = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM raw_keywords WHERE session_id = ? AND is_filtered = 1", (session_id,))
        filtered_raw = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM product_opportunities WHERE session_id = ?", (session_id,))
        total_opportunities = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM product_opportunities WHERE session_id = ? AND is_product_to_sell = 1 AND opportunity_score >= 7.0", (session_id,))
        sweet_spot_count = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM pending_ai_queue WHERE status = 'pending' AND session_id = ?", (session_id,))
        pending_ai_count = cursor.fetchone()[0]
    else:
        cursor.execute("SELECT COUNT(*) FROM raw_keywords")
        total_raw = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM raw_keywords WHERE is_filtered = 1")
        filtered_raw = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM product_opportunities")
        total_opportunities = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM product_opportunities WHERE is_product_to_sell = 1 AND opportunity_score >= 7.0")
        sweet_spot_count = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM pending_ai_queue WHERE status = 'pending'")
        pending_ai_count = cursor.fetchone()[0]
        
    conn.close()
    return {
        "total_raw_keywords": total_raw,
        "filtered_out": filtered_raw,
        "analyzed_opportunities": total_opportunities,
        "sweet_spot_gems": sweet_spot_count,
        "pending_ai_count": pending_ai_count
    }

def enqueue_pending_ai_keyword(data: dict):
    """Đưa từ khóa + SERP snippets vào hàng đợi để Antigravity IDE phân tích (0đ API Key)."""
    kw = (data.get("keyword", "") or "").lower().strip()
    if not kw:
        return
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO pending_ai_queue (
            keyword, seed_term, search_volume, serp_snippets,
            topic_mode, topic, session_id, location_name, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        ON CONFLICT(keyword) DO UPDATE SET
            seed_term = excluded.seed_term,
            search_volume = CASE WHEN excluded.search_volume > 0 THEN excluded.search_volume ELSE pending_ai_queue.search_volume END,
            serp_snippets = excluded.serp_snippets,
            topic_mode = excluded.topic_mode,
            topic = excluded.topic,
            session_id = excluded.session_id,
            location_name = excluded.location_name,
            status = 'pending',
            created_at = CURRENT_TIMESTAMP
    """, (
        kw,
        data.get("seed_term", ""),
        int(data.get("search_volume") or 0),
        json.dumps(data.get("serp_snippets", []), ensure_ascii=False),
        data.get("topic_mode", "topic_1"),
        data.get("topic", ""),
        data.get("session_id", ""),
        data.get("location_name", "")
    ))
    conn.commit()
    conn.close()

def get_pending_ai_queue(limit: int = 50, session_id: str = "") -> list[dict]:
    """Lấy danh sách từ khóa đang chờ Antigravity phân tích."""
    conn = get_connection()
    cursor = conn.cursor()
    if session_id and session_id != "all":
        cursor.execute("""
            SELECT id, keyword, seed_term, search_volume, serp_snippets, topic_mode, topic, session_id, location_name, created_at
            FROM pending_ai_queue
            WHERE status = 'pending' AND session_id = ?
            ORDER BY id ASC LIMIT ?
        """, (session_id, limit))
    else:
        cursor.execute("""
            SELECT id, keyword, seed_term, search_volume, serp_snippets, topic_mode, topic, session_id, location_name, created_at
            FROM pending_ai_queue
            WHERE status = 'pending'
            ORDER BY id ASC LIMIT ?
        """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    res = []
    for r in rows:
        d = dict(r)
        try:
            d["serp_snippets"] = json.loads(d.get("serp_snippets") or "[]")
        except Exception:
            d["serp_snippets"] = []
        res.append(d)
    return res

def mark_pending_ai_done(keyword: str):
    """Đánh dấu từ khóa đã được Antigravity phân tích xong."""
    kw = (keyword or "").lower().strip()
    if not kw:
        return
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE pending_ai_queue SET status = 'done', claimed_at = NULL WHERE keyword = ?", (kw,))
    conn.commit()
    conn.close()

def get_pending_ai_count() -> int:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT COUNT(*) FROM pending_ai_queue WHERE status = 'pending'")
        cnt = cursor.fetchone()[0]
    except Exception:
        cnt = 0
    conn.close()
    return cnt

def claim_pending_ai_batch(limit: int = 20, session_id: str = "", lease_minutes: int = 10) -> list[dict]:
    """Cấp phát độc quyền 1 batch từ khóa cho 1 máy Antigravity (chống trùng việc giữa nhiều máy).
    Tự động nhả các mục bị kẹt ở trạng thái 'processing' quá `lease_minutes` phút về lại 'pending'."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE;")
        # 1. Tự động giải phóng các tác vụ quá hạn (máy trạm rớt mạng giữa chừng)
        cursor.execute(
            """
            UPDATE pending_ai_queue
            SET status = 'pending', claimed_at = NULL
            WHERE status = 'processing'
              AND claimed_at IS NOT NULL
              AND datetime(claimed_at) <= datetime('now', ?)
            """,
            (f"-{int(lease_minutes)} minutes",),
        )

        # 2. Lấy batch pending mới nhất
        if session_id and session_id != "all":
            cursor.execute(
                """
                SELECT id, keyword, seed_term, search_volume, serp_snippets, topic_mode, topic, session_id, location_name, created_at
                FROM pending_ai_queue
                WHERE status = 'pending' AND session_id = ?
                ORDER BY id ASC LIMIT ?
                """,
                (session_id, int(limit)),
            )
        else:
            cursor.execute(
                """
                SELECT id, keyword, seed_term, search_volume, serp_snippets, topic_mode, topic, session_id, location_name, created_at
                FROM pending_ai_queue
                WHERE status = 'pending'
                ORDER BY id ASC LIMIT ?
                """,
                (int(limit),),
            )
        rows = cursor.fetchall()

        # 3. Đánh dấu 'processing' ngay trong cùng transaction
        if rows:
            ids = [r["id"] for r in rows]
            placeholders = ",".join("?" for _ in ids)
            cursor.execute(
                f"UPDATE pending_ai_queue SET status = 'processing', claimed_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
                ids,
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    res = []
    for r in rows:
        d = dict(r)
        try:
            d["serp_snippets"] = json.loads(d.get("serp_snippets") or "[]")
        except Exception:
            d["serp_snippets"] = []
        res.append(d)
    return res

def get_pending_ai_metadata(keyword: str) -> dict | None:
    """Tra ngược metadata gốc (topic, session_id, search_volume, serp_snippets) từ pending_ai_queue
    để tự động kế thừa khi AI gửi thiếu trường."""
    kw = (keyword or "").lower().strip()
    if not kw:
        return None
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT keyword, seed_term, search_volume, serp_snippets, topic_mode, topic, session_id, location_name
        FROM pending_ai_queue
        WHERE keyword = ?
        LIMIT 1
        """,
        (kw,),
    )
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    try:
        d["serp_snippets"] = json.loads(d.get("serp_snippets") or "[]")
    except Exception:
        d["serp_snippets"] = []
    return d

def export_to_csv(session_id=None, topic_name=None, export_dir=None):
    """Xuất file CSV ra thư mục rõ ràng, trả về đường dẫn tuyệt đối, thư mục và số lượng bản ghi."""
    if not export_dir:
        export_dir = Path(BASE_DIR) / "Bao_Cao_Xuat"
    else:
        export_dir = Path(export_dir)
        
    export_dir.mkdir(parents=True, exist_ok=True)
    
    now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    clean_topic = "Tat_Ca"
    if topic_name and topic_name.strip():
        clean_topic = re.sub(r'[^\w\s-]', '', topic_name).strip().replace(' ', '_')[:30]
        
    filename = f"Bao_Cao_Co_Hoi_{clean_topic}_{now_str}.csv"
    full_path = export_dir / filename
    
    conn = get_connection()
    cursor = conn.cursor()
    
    if session_id and session_id != "all":
        cursor.execute("""
            SELECT keyword, search_volume, entity_name, opportunity_score, search_intent, category, is_product_to_sell, topic, ai_summary, created_at
            FROM product_opportunities
            WHERE session_id = ?
            ORDER BY opportunity_score DESC
        """, (session_id,))
    else:
        cursor.execute("""
            SELECT keyword, search_volume, entity_name, opportunity_score, search_intent, category, is_product_to_sell, topic, ai_summary, created_at
            FROM product_opportunities
            ORDER BY opportunity_score DESC
        """)
        
    rows = cursor.fetchall()
    conn.close()
    
    with open(full_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Từ Khóa", "Lượt Tìm Kiếm (Vol)", "Tên Sản Phẩm / Hoạt Chất", "Điểm Cơ Hội (1-10)", "Ý Định Tìm Kiếm", "Danh Mục", "Là Sản Phẩm Bán Được", "Chủ Đề / Đợt Quét", "AI Tóm Tắt Công Dụng", "Ngày Phân Tích"])
        for r in rows:
            writer.writerow([
                r["keyword"],
                r["search_volume"] if r["search_volume"] else "",
                r["entity_name"],
                r["opportunity_score"],
                r["search_intent"],
                r["category"],
                "Có" if r["is_product_to_sell"] == 1 else "Không",
                r["topic"] or "Chung",
                r["ai_summary"],
                r["created_at"]
            ])
            
    return {
        "filepath": str(full_path.resolve()),
        "folder": str(export_dir.resolve()),
        "filename": filename,
        "count": len(rows)
    }


# ============================================================
# QUẢN LÝ CHỦ ĐỀ NGHIÊN CỨU DYNAMIC (ADMIN TỰ THÊM, SỬA, XÓA)
# ============================================================
def get_research_topics() -> list[dict]:
    """Lấy danh sách tất cả các chủ đề nghiên cứu (chủ đề mới tạo từ IDE/Admin hiện lên đầu để dễ chọn ngay)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, description, seed_keywords, filter_keywords, ai_role_prompt, is_default, created_at
        FROM research_topics
        ORDER BY is_default ASC, created_at DESC, id DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_research_topic_by_id(topic_id: str) -> dict | None:
    """Lấy thông tin chi tiết của một chủ đề nghiên cứu theo ID."""
    if not topic_id:
        topic_id = "topic_1"
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, description, seed_keywords, filter_keywords, ai_role_prompt, is_default, created_at
        FROM research_topics
        WHERE id = ?
    """, (topic_id,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None

def create_research_topic(name: str, description: str = "", seed_keywords: str = "", filter_keywords: str = "", ai_role_prompt: str = "") -> dict:
    """Tạo chủ đề nghiên cứu mới do Admin tùy biến (is_default = 0)."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Tên chủ đề không được để trống!")
    
    topic_id = f"topic_custom_{int(time.time())}"
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO research_topics (id, name, description, seed_keywords, filter_keywords, ai_role_prompt, is_default, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?);
    """, (topic_id, clean_name, description.strip(), seed_keywords.strip(), filter_keywords.strip(), ai_role_prompt.strip(), now_str))
    conn.commit()
    conn.close()

    return {
        "id": topic_id,
        "name": clean_name,
        "description": description.strip(),
        "seed_keywords": seed_keywords.strip(),
        "filter_keywords": filter_keywords.strip(),
        "ai_role_prompt": ai_role_prompt.strip(),
        "is_default": 0,
        "created_at": now_str
    }

def update_research_topic(topic_id: str, name: str, description: str = "", seed_keywords: str = "", filter_keywords: str = "", ai_role_prompt: str = "") -> bool:
    """Cập nhật thông tin chủ đề nghiên cứu."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Tên chủ đề không được để trống!")

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT is_default, name FROM research_topics WHERE id = ?", (topic_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return False

    if row["is_default"] == 1:
        # Chủ đề khóa cứng mặc định: giữ nguyên tên hiển thị để bảo toàn hệ thống
        cursor.execute("""
            UPDATE research_topics
            SET description = ?, seed_keywords = ?, filter_keywords = ?, ai_role_prompt = ?
            WHERE id = ?
        """, (description.strip(), seed_keywords.strip(), filter_keywords.strip(), ai_role_prompt.strip(), topic_id))
    else:
        cursor.execute("""
            UPDATE research_topics
            SET name = ?, description = ?, seed_keywords = ?, filter_keywords = ?, ai_role_prompt = ?
            WHERE id = ?
        """, (clean_name, description.strip(), seed_keywords.strip(), filter_keywords.strip(), ai_role_prompt.strip(), topic_id))

    conn.commit()
    conn.close()
    return True

def delete_research_topic(topic_id: str) -> tuple[bool, str]:
    """Xóa chủ đề nghiên cứu. Tuyệt đối chặn xóa 2 chủ đề mặc định khóa cứng."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT is_default, name FROM research_topics WHERE id = ?", (topic_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return False, "Không tìm thấy chủ đề cần xóa!"

    if row["is_default"] == 1:
        conn.close()
        return False, f"Chủ đề '{row['name']}' là chủ đề mặc định khóa cứng của hệ thống, không thể xóa!"

    cursor.execute("DELETE FROM research_topics WHERE id = ?;", (topic_id,))
    conn.commit()
    conn.close()
    return True, f"Đã xóa thành công chủ đề '{row['name']}'."


# ============================================================
# QUẢN LÝ LỊCH SỬ SOI REVIEW (SHOPEE & TIKTOK SHOP)
# ============================================================
def save_review_audit(audit: dict) -> int:
    """Lưu kết quả Soi Review (Điểm Tin Cậy 0-100 + bằng chứng gốc) vào SQLite."""
    conn = get_connection()
    cursor = conn.cursor()
    stats = audit.get("stats", {}) or {}
    cursor.execute("""
        INSERT INTO review_audits (
            product_name, product_url, platform, trust_score, tier, tier_label,
            total_reviews, real_defect_count, severe_count, shipping_count, flagged_5star_count,
            components_json, reasons_json, evidence_json, applied_caps_json, ai_notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        audit.get("product_name", "Sản phẩm"),
        audit.get("product_url", ""),
        audit.get("platform", "Shopee"),
        int(audit.get("trust_score", 0)),
        audit.get("tier", "yellow"),
        audit.get("tier_label", ""),
        int(stats.get("total_reviews", 0)),
        int(stats.get("real_defect_count", 0)),
        int(stats.get("severe_count", 0)),
        int(stats.get("shipping_count", 0)),
        int(stats.get("flagged_5star_count", 0)),
        json.dumps(audit.get("components", {}), ensure_ascii=False),
        json.dumps(audit.get("top_reasons", []), ensure_ascii=False),
        json.dumps(audit.get("evidence", {}), ensure_ascii=False),
        json.dumps(audit.get("applied_caps", []), ensure_ascii=False),
        audit.get("ai_notes", ""),
    ))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return int(new_id)


def get_review_audits(limit: int = 50, search: str = "", audit_id: int = 0) -> list[dict]:
    """Lấy danh sách lịch sử Soi Review từ SQLite (mới nhất lên đầu)."""
    conn = get_connection()
    cursor = conn.cursor()
    if audit_id and int(audit_id) > 0:
        cursor.execute("SELECT * FROM review_audits WHERE id = ? LIMIT 1", (int(audit_id),))
    elif search and search.strip():
        like = f"%{search.strip()}%"
        cursor.execute(
            "SELECT * FROM review_audits WHERE product_name LIKE ? OR product_url LIKE ? OR platform LIKE ? ORDER BY id DESC LIMIT ?",
            (like, like, like, int(limit)),
        )
    else:
        cursor.execute("SELECT * FROM review_audits ORDER BY id DESC LIMIT ?", (int(limit),))
    rows = cursor.fetchall()
    conn.close()

    results = []
    for r in rows:
        d = dict(r)
        for col, fallback in [
            ("components_json", {}),
            ("reasons_json", []),
            ("evidence_json", {}),
            ("applied_caps_json", []),
            ("ai_strategy_json", {}),
        ]:
            try:
                d[col.replace("_json", "")] = json.loads(d.get(col) or json.dumps(fallback))
            except Exception:
                d[col.replace("_json", "")] = fallback
        results.append(d)
    return results


def save_review_ai_strategy(audit_id: int, strategy: dict) -> bool:
    """Lưu đánh giá chiến lược AI (Điểm mạnh, Cần khắc phục, Đề xuất Nên/Không nên làm) từ MCP vào SQLite."""
    conn = get_connection()
    cursor = conn.cursor()
    verdict = str(strategy.get("verdict") or "").strip()
    reason = str(strategy.get("verdict_reason") or "").strip()
    short_note = f"[{verdict}] {reason}".strip() if verdict else reason
    cursor.execute(
        "UPDATE review_audits SET ai_strategy_json = ?, ai_notes = ? WHERE id = ?",
        (json.dumps(strategy, ensure_ascii=False), short_note, int(audit_id)),
    )
    changed = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def update_review_audit_ai_notes(audit_id: int, ai_notes: str) -> bool:
    """Lưu ghi chú phân tích nỗi đau khách hàng từ Antigravity IDE vào bản Soi Review."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE review_audits SET ai_notes = ? WHERE id = ?", (ai_notes.strip(), int(audit_id)))
    changed = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def delete_review_audit(audit_id: int) -> bool:
    """Xóa 1 bản ghi Soi Review theo ID."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM review_audits WHERE id = ?", (int(audit_id),))
    changed = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return changed


# ============================================================
# QUẢN LÝ NGHIÊN CỨU TỪ KHÓA SẢN PHẨM THUỐC SỈ (THUOCSI.VN)
# ============================================================
def get_thuocsi_scanned_keys(category_tag: str = "") -> tuple[set[str], set[str]]:
    """Lấy tập hợp toàn bộ (SKU, tên sản phẩm chuẩn hóa) đã quét để chống trùng tuyệt đối kể cả khi nhiều NCC bán cùng 1 SP."""
    conn = get_connection()
    cursor = conn.cursor()
    if category_tag and category_tag.strip():
        cursor.execute("SELECT sku, original_name FROM thuocsi_products WHERE category_tag = ?", (category_tag.strip(),))
    else:
        cursor.execute("SELECT sku, original_name FROM thuocsi_products")
    skus = set()
    names = set()
    for r in cursor.fetchall():
        if r[0]:
            skus.add(str(r[0]))
        if r[1]:
            names.add(re.sub(r"\s+", " ", str(r[1]).strip().lower()))
    conn.close()
    return skus, names


def get_thuocsi_scanned_skus(category_tag: str = "") -> set[str]:
    """Lấy tập hợp toàn bộ SKU đã quét để đảm bảo đợt sau bốc tiếp 100% KHÔNG TRÙNG."""
    skus, _ = get_thuocsi_scanned_keys(category_tag=category_tag)
    return skus


def get_thuocsi_last_page(category_tag: str = "VDCL") -> int:
    """Lấy trang lớn nhất đã quét trong danh mục để bốc tiếp nhanh chóng."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT MAX(page_number) FROM thuocsi_products WHERE category_tag = ?", (category_tag.strip() or "VDCL",))
    row = cursor.fetchone()
    conn.close()
    return int(row[0]) if row and row[0] else 1


def save_thuocsi_product(data: dict) -> int:
    """Lưu kết quả nghiên cứu 1 sản phẩm Thuốc Sỉ (kèm tên gốc & trạng thái kho) vào SQLite."""
    sku = str(data.get("sku") or "").strip()
    if not sku:
        return 0
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO thuocsi_products (
            sku, product_id, original_name, slug, product_url, seller_name, image_url,
            category_tag, page_number, search_keyword, suggest_count, commercial_suggest_count,
            suggest_samples_json, serp_count, serp_snippets_json, demand_score, verdict, reason,
            ai_verdict_done, is_selected, stock_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(sku) DO UPDATE SET
            original_name=excluded.original_name,
            product_url=excluded.product_url,
            seller_name=excluded.seller_name,
            image_url=excluded.image_url,
            page_number=excluded.page_number,
            search_keyword=excluded.search_keyword,
            suggest_count=excluded.suggest_count,
            commercial_suggest_count=excluded.commercial_suggest_count,
            suggest_samples_json=excluded.suggest_samples_json,
            serp_count=excluded.serp_count,
            serp_snippets_json=excluded.serp_snippets_json,
            demand_score=excluded.demand_score,
            verdict=excluded.verdict,
            reason=excluded.reason,
            stock_status=excluded.stock_status
    """, (
        sku,
        int(data.get("product_id") or 0),
        str(data.get("original_name") or "").strip(),
        str(data.get("slug") or "").strip(),
        str(data.get("product_url") or "").strip(),
        str(data.get("seller_name") or "").strip(),
        str(data.get("image_url") or "").strip(),
        str(data.get("category_tag") or "VDCL").strip(),
        int(data.get("page_number") or 1),
        str(data.get("search_keyword") or "").strip(),
        int(data.get("suggest_count") or 0),
        int(data.get("commercial_suggest_count") or 0),
        json.dumps(data.get("suggest_samples") or [], ensure_ascii=False),
        int(data.get("serp_count") or 0),
        json.dumps(data.get("serp_snippets") or [], ensure_ascii=False),
        float(data.get("demand_score") or 0.0),
        str(data.get("verdict") or "CÂN NHẮC").strip(),
        str(data.get("reason") or "").strip(),
        int(data.get("ai_verdict_done") or 0),
        int(data.get("is_selected") or 0),
        str(data.get("stock_status") or data.get("status") or "").strip(),
    ))
    rid = cursor.lastrowid
    conn.commit()
    conn.close()
    return int(rid)


def toggle_thuocsi_selected(sku: str, is_selected: bool) -> bool:
    """Đánh dấu / bỏ đánh dấu ⭐ Đã Chọn Đăng Bán cho 1 sản phẩm Thuốc Sỉ."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE thuocsi_products SET is_selected = ? WHERE sku = ?",
        (1 if is_selected else 0, str(sku or "").strip()),
    )
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def update_thuocsi_ai_verdict(sku: str, verdict: str, demand_score: float, reason: str) -> bool:
    """Cập nhật kết luận thẩm định từ AI (MCP) cho sản phẩm Thuốc Sỉ."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE thuocsi_products SET verdict = ?, demand_score = ?, reason = ?, ai_verdict_done = 1 WHERE sku = ?",
        (verdict.strip(), float(demand_score), reason.strip(), sku.strip()),
    )
    ok = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def get_thuocsi_products(
    category_tag: str = "",
    verdict: str = "",
    search: str = "",
    limit: int = 100,
    only_unreviewed: bool = False,
    only_selected: bool = False,
    sort_by: str = "score_desc",
    offset: int = 0,
) -> list[dict]:
    """Lấy danh sách sản phẩm Thuốc Sỉ đã nghiên cứu hỗ trợ phân trang, lọc Đã Chọn và sắp xếp."""
    conn = get_connection()
    cursor = conn.cursor()
    clauses = []
    params: list = []

    if category_tag and category_tag.strip() and category_tag.strip().lower() != "all":
        clauses.append("category_tag = ?")
        params.append(category_tag.strip())
    if verdict and verdict.strip() and verdict.strip().lower() not in ("all", "selected"):
        clauses.append("verdict = ?")
        params.append(verdict.strip())
    if only_selected or (verdict and verdict.strip().lower() == "selected"):
        clauses.append("is_selected = 1")
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(original_name LIKE ? OR search_keyword LIKE ? OR seller_name LIKE ? OR sku LIKE ?)")
        params.extend([like, like, like, like])
    if only_unreviewed:
        clauses.append("ai_verdict_done = 0")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_map = {
        "score_desc": "demand_score DESC, suggest_count DESC, id DESC",
        "suggest_desc": "suggest_count DESC, demand_score DESC, id DESC",
        "newest": "id DESC",
    }
    order_sql = order_map.get(sort_by, "demand_score DESC, suggest_count DESC, id DESC")
    safe_limit = max(1, min(int(limit), 5000))
    safe_offset = max(0, int(offset))
    params.extend([safe_limit, safe_offset])
    cursor.execute(
        f"SELECT * FROM thuocsi_products {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
        params,
    )
    rows = cursor.fetchall()
    conn.close()

    out = []
    for r in rows:
        d = dict(r)
        for col in ("suggest_samples_json", "serp_snippets_json"):
            try:
                d[col.replace("_json", "")] = json.loads(d.get(col) or "[]")
            except Exception:
                d[col.replace("_json", "")] = []
        out.append(d)
    return out


def count_thuocsi_products(category_tag: str = "", verdict: str = "", search: str = "", only_selected: bool = False) -> int:
    """Đếm tổng số bản ghi khớp bộ lọc để phân trang UI chính xác cho toàn bộ 7.427+ sản phẩm."""
    conn = get_connection()
    cursor = conn.cursor()
    clauses = []
    params: list = []
    if category_tag and category_tag.strip() and category_tag.strip().lower() != "all":
        clauses.append("category_tag = ?")
        params.append(category_tag.strip())
    if verdict and verdict.strip() and verdict.strip().lower() not in ("all", "selected"):
        clauses.append("verdict = ?")
        params.append(verdict.strip())
    if only_selected or (verdict and verdict.strip().lower() == "selected"):
        clauses.append("is_selected = 1")
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(original_name LIKE ? OR search_keyword LIKE ? OR seller_name LIKE ? OR sku LIKE ?)")
        params.extend([like, like, like, like])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    cursor.execute(f"SELECT COUNT(*) FROM thuocsi_products {where_sql}", params)
    cnt = int(cursor.fetchone()[0] or 0)
    conn.close()
    return cnt


def get_thuocsi_stats(category_tag: str = "VDCL") -> dict:
    """Thống kê tiến độ quét Thuốc Sỉ: tổng quét, NÊN BÁN / CÂN NHẮC / BỎ QUA, Đã chọn đăng bán, trang hiện tại."""
    conn = get_connection()
    cursor = conn.cursor()
    tag = (category_tag or "VDCL").strip()
    if tag and tag.lower() != "all":
        cursor.execute("""
            SELECT
                COUNT(*) as total_scanned,
                SUM(CASE WHEN verdict = 'NÊN BÁN' THEN 1 ELSE 0 END) as should_sell,
                SUM(CASE WHEN verdict = 'CÂN NHẮC' THEN 1 ELSE 0 END) as consider,
                SUM(CASE WHEN verdict = 'BỎ QUA' THEN 1 ELSE 0 END) as skip_count,
                SUM(CASE WHEN is_selected = 1 THEN 1 ELSE 0 END) as selected_count,
                SUM(CASE WHEN ai_verdict_done = 0 THEN 1 ELSE 0 END) as pending_ai,
                COALESCE(MAX(page_number), 0) as max_page
            FROM thuocsi_products
            WHERE category_tag = ?
        """, (tag,))
    else:
        cursor.execute("""
            SELECT
                COUNT(*) as total_scanned,
                SUM(CASE WHEN verdict = 'NÊN BÁN' THEN 1 ELSE 0 END) as should_sell,
                SUM(CASE WHEN verdict = 'CÂN NHẮC' THEN 1 ELSE 0 END) as consider,
                SUM(CASE WHEN verdict = 'BỎ QUA' THEN 1 ELSE 0 END) as skip_count,
                SUM(CASE WHEN is_selected = 1 THEN 1 ELSE 0 END) as selected_count,
                SUM(CASE WHEN ai_verdict_done = 0 THEN 1 ELSE 0 END) as pending_ai,
                COALESCE(MAX(page_number), 0) as max_page
            FROM thuocsi_products
        """)
    row = cursor.fetchone()
    conn.close()
    return {
        "total_scanned": int(row["total_scanned"] or 0),
        "should_sell": int(row["should_sell"] or 0),
        "consider": int(row["consider"] or 0),
        "skip_count": int(row["skip_count"] or 0),
        "selected_count": int(row["selected_count"] or 0),
        "pending_ai": int(row["pending_ai"] or 0),
        "max_page": int(row["max_page"] or 0),
    }


def reset_thuocsi_category(category_tag: str = "VDCL") -> int:
    """Xóa lịch sử quét của 1 danh mục Thuốc Sỉ (để quét lại từ trang 1 nếu cần)."""
    conn = get_connection()
    cursor = conn.cursor()
    if category_tag and category_tag.strip().lower() != "all":
        cursor.execute("DELETE FROM thuocsi_products WHERE category_tag = ?", (category_tag.strip(),))
    else:
        cursor.execute("DELETE FROM thuocsi_products")
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    return int(deleted)


def export_thuocsi_csv(category_tag: str = "VDCL", verdict: str = "") -> dict:
    """Xuất báo cáo sản phẩm Thuốc Sỉ kèm TÊN GỐC, trạng thái Đã Chọn và kết luận NÊN BÁN ra CSV/Excel."""
    export_dir = Path(BASE_DIR) / "Bao_Cao_Xuat"
    export_dir.mkdir(parents=True, exist_ok=True)
    now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    tag_clean = re.sub(r"[^\w-]", "", category_tag or "VDCL") or "VDCL"
    suffix = "_DaChon" if (verdict or "").lower() == "selected" else ""
    filename = f"ThuocSi_{tag_clean}{suffix}_{now_str}.csv"
    full_path = export_dir / filename

    items = get_thuocsi_products(
        category_tag=category_tag,
        verdict=verdict,
        only_selected=((verdict or "").lower() == "selected"),
        limit=5000,
    )
    with open(full_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Đã Chọn Đăng Bán", "Kết Luận", "Điểm Nhu Cầu (1-10)", "Tên Gốc Thuốc Sỉ", "Trạng Thái Kho",
            "SKU", "Nhà Cung Cấp", "Từ Khóa Nghiên Cứu", "Gợi Ý Google (Tổng)", "Gợi Ý Mua Hàng",
            "Lý Do Đánh Giá", "Trang #", "Link Sản Phẩm Thuốc Sỉ", "Ngày Quét"
        ])
        for it in items:
            writer.writerow([
                "ĐÃ CHỌN" if it.get("is_selected") else "",
                it.get("verdict", ""),
                it.get("demand_score", 0),
                it.get("original_name", ""),
                it.get("stock_status", ""),
                it.get("sku", ""),
                it.get("seller_name", ""),
                it.get("search_keyword", ""),
                it.get("suggest_count", 0),
                it.get("commercial_suggest_count", 0),
                it.get("reason", ""),
                it.get("page_number", 1),
                it.get("product_url", ""),
                it.get("created_at", ""),
            ])

    return {
        "filepath": str(full_path.resolve()),
        "folder": str(export_dir.resolve()),
        "filename": filename,
        "count": len(items),
    }
