"""
Thuocsi.vn Product Keyword Research Engine (Real-Time)
- Nhận danh sách sản phẩm bốc từ Thuocsi.vn (không trùng SKU)
- Tách từ khóa tìm kiếm sạch từ tên gốc Thuốc Sỉ
- Quét nhu cầu tìm kiếm thực tế qua Google Suggest VN (100% miễn phí) + Serper.dev (nếu có key)
- Chấm Điểm Nhu Cầu (1.0 - 10.0) & Kết luận ngay: NÊN BÁN / CÂN NHẮC / BỎ QUA
- Lưu toàn bộ kết quả kèm TÊN GỐC sản phẩm vào SQLite (thuocsi_products)
"""

import os
import re
import time
import json
import urllib.request
import urllib.parse
import ssl
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import config
import database
from scrapers.thuocsi_client import ThuocsiClient, parse_thuocsi_category

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9",
}

# Các cụm mô tả đóng gói / combo / công dụng chung ở đầu tên Thuốc Sỉ cần bóc để lấy đúng tên sản phẩm/thương hiệu
_PREFIX_NOISE_RE = re.compile(
    r"^(?:combo\s*\d*\s*|thùng\s*\d*\s*|lốc\s*\d*\s*|set\s*\d*\s*|hộp\s*\d*\s*|"
    r"thực phẩm bảo vệ sức khỏe\s*|thực phẩm bổ sung\s*|thực phẩm chức năng\s*|tpbvsk\s*|tpcn\s*|"
    r"bổ sung\s+canxi\s*|bổ sung\s+vitamin\s*|bổ sung\s+sắt\s*|bổ sung\s+kẽm\s*|"
    r"hỗ trợ\s+loãng xương\s*|hỗ trợ\s+giảm ho\s*|hỗ trợ\s+tiêu hóa\s*|hỗ trợ\s+gan\s*|hỗ trợ\s+giấc ngủ\s*|"
    r"tăng cường\s+máu não\s*|tăng cường\s+sức đề kháng\s*|tăng cường\s+sinh lý\s*|"
    r"nội tiết tố\s*|bột sủi thanh nhiệt\s*|viên uống\s*|kẹo giải rượu\s*)",
    re.IGNORECASE,
)

_COMMERCIAL_MARKERS = [
    "giá", "mua ở đâu", "review", "có tốt không", "chính hãng",
    "cách dùng", "tác dụng", "công dụng", "uống như thế nào", "long châu", "pharmacity"
]


# Đuôi tên nhà sản xuất / dạng công ty thường dính ở cuối tên Thuốc Sỉ làm lệch gợi ý Google
_TRAILING_COMPANY_RE = re.compile(
    r"\b(?:pt\s+sari|tnhh|công ty|cty|v-biotech|biotech|pharma|pharmaceuticals?|nutrition|laboratories?|ltd|inc)\b.*$",
    re.IGNORECASE,
)


def extract_clean_product_keyword(original_name: str) -> str:
    """Rút gọn tên gốc Thuốc Sỉ thành đúng tên sản phẩm/thương hiệu khách hay gõ Google.
    VD: 'Bột sủi thanh nhiệt sensa cools pt sari (lốc/6h/6g)' -> 'sensa cools'
        'Combo 20 Multi-opc opc (tube/20 viên sủi)' -> 'Multi-opc'
    """
    name = (original_name or "").strip()
    if not name:
        return ""

    # 1. Bỏ quy cách đóng gói trong ngoặc: (C/30v), (H/30o/10ml), (Lốc/6h/6g)...
    cleaned = re.sub(r"\([^)]*\)", " ", name)
    cleaned = re.sub(r"\[[^\]]*\]", " ", cleaned)

    # 2. Bỏ lặp các tiền tố Combo / Công dụng chung ở đầu
    for _ in range(4):
        next_cleaned = _PREFIX_NOISE_RE.sub("", cleaned.strip())
        if next_cleaned == cleaned.strip():
            break
        cleaned = next_cleaned

    # 3. Bỏ đuôi tên nhà sản xuất (pt sari, v-biotech, pharma...) nếu phần còn lại >= 4 ký tự
    no_tail = _TRAILING_COMPANY_RE.sub("", cleaned).strip(" -–|,./")
    if len(no_tail) >= 4:
        cleaned = no_tail

    # 4. Bỏ đơn vị hàm lượng/quy cách dư (30v, 100ml, 500mg...)
    cleaned = re.sub(r"\b\d+\s*(?:viên|gói|ống|chai|lọ|hộp|tuýp|ml|mg|mcg|g|gr|kg|v|h)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–|,./")

    # 5. Khử từ lặp ở cuối (vd: 'Multi-opc opc' -> 'Multi-opc')
    words = cleaned.split()
    if len(words) >= 2 and words[-1].lower() in words[-2].lower():
        words = words[:-1]

    # 6. Nếu còn dài > 4 từ, ưu tiên lấy 4 từ lõi
    if len(words) > 4:
        words = words[:4]

    result = " ".join(words).strip()
    return result if len(result) >= 3 else name[:50].strip()


def _fetch_google_suggest(query: str) -> list[str]:
    if not query or len(query) < 2:
        return []
    url = f"https://suggestqueries.google.com/complete/search?client=chrome&hl=vi&gl=vn&q={urllib.parse.quote(query)}"
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=6, context=_SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
                return [str(s).strip() for s in data[1] if isinstance(s, str) and s.strip()]
    except Exception:
        pass
    return []


def _fetch_serper_count(query: str) -> tuple[int, list[dict[str, str]]]:
    serper_key = (getattr(config, "SERPER_API_KEY", "") or os.getenv("SERPER_API_KEY", "")).strip()
    if not serper_key or not query:
        return 0, []
    try:
        req = urllib.request.Request(
            "https://google.serper.dev/search",
            data=json.dumps({"q": query, "gl": "vn", "hl": "vi", "num": 5}).encode("utf-8"),
            headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=7, context=_SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        organic = data.get("organic") or []
        snippets = [
            {"title": str(o.get("title") or ""), "snippet": str(o.get("snippet") or "")}
            for o in organic[:4]
        ]
        related_cnt = len(data.get("relatedSearches") or [])
        return len(organic) + related_cnt, snippets
    except Exception:
        return 0, []


def evaluate_single_thuocsi_product(item: dict[str, Any], use_serper: bool = False) -> dict[str, Any]:
    """Nghiên cứu nhu cầu từ khóa thực tế cho 1 sản phẩm Thuốc Sỉ và trả kết luận NÊN BÁN / CÂN NHẮC / BỎ QUA."""
    original_name = item.get("original_name", "")
    kw = extract_clean_product_keyword(original_name)

    # Nếu từ khóa dài >= 4 từ mà Google Suggest trả ít, thử thêm bản ngắn 3 từ (tên thương hiệu/sản phẩm lõi)
    base_suggs = _fetch_google_suggest(kw)
    short_kw = " ".join(kw.split()[:3]) if len(kw.split()) > 3 else ""
    if len(base_suggs) < 3 and short_kw and short_kw.lower() != kw.lower():
        alt_suggs = _fetch_google_suggest(short_kw)
        if len(alt_suggs) > len(base_suggs):
            kw = short_kw
            base_suggs = alt_suggs

    # Kiểm tra ý định mua hàng trực tiếp (giá, review)
    price_suggs = _fetch_google_suggest(f"{kw} giá")
    review_suggs = _fetch_google_suggest(f"{kw} review")

    all_suggs = list(dict.fromkeys(base_suggs + price_suggs + review_suggs))
    suggest_count = len(all_suggs)
    commercial_suggs = [
        s for s in all_suggs
        if any(m in s.lower() for m in _COMMERCIAL_MARKERS)
    ]
    commercial_count = len(commercial_suggs)

    serp_count = 0
    serp_snippets: list[dict[str, str]] = []
    if use_serper:
        serp_count, serp_snippets = _fetch_serper_count(kw)

    # Tính điểm nhu cầu thực tế (thang 1.0 - 10.0)
    score = 2.0
    if suggest_count >= 12:
        score += 4.5
    elif suggest_count >= 7:
        score += 3.5
    elif suggest_count >= 4:
        score += 2.3
    elif suggest_count >= 1:
        score += 1.2

    if commercial_count >= 4:
        score += 2.5
    elif commercial_count >= 2:
        score += 1.7
    elif commercial_count >= 1:
        score += 0.9

    if serp_count >= 6:
        score += 0.8
    elif serp_count >= 3:
        score += 0.4

    # Thưởng nhẹ nếu có từ khóa gốc xuất hiện trong gợi ý đầu tiên (đúng tên SP khách nhớ)
    if base_suggs and any(w.lower() in base_suggs[0].lower() for w in kw.split()[:2] if len(w) >= 3):
        score += 0.3

    score = round(min(10.0, max(1.0, score)), 1)

    if score >= 7.0:
        verdict = "NÊN BÁN"
        reason = (
            f"Nhu cầu tìm kiếm cao ({suggest_count} gợi ý Google, {commercial_count} truy vấn mua/giá/review). "
            f"Khách hàng chủ động tìm tên '{kw}' — rất tiềm năng để đăng bán."
        )
    elif score >= 4.5:
        verdict = "CÂN NHẮC"
        reason = (
            f"Nhu cầu ở mức trung bình ({suggest_count} gợi ý Google, {commercial_count} truy vấn mua hàng). "
            f"Có thể bán kèm hoặc cần chạy quảng cáo/seeding thêm."
        )
    else:
        verdict = "BỎ QUA"
        reason = (
            f"Rất ít hoặc không có lượt tìm kiếm tự nhiên cho '{kw}' ({suggest_count} gợi ý Google). "
            f"Rủi ro tồn hàng cao nếu bán kênh tìm kiếm."
        )

    return {
        **item,
        "search_keyword": kw,
        "suggest_count": suggest_count,
        "commercial_suggest_count": commercial_count,
        "suggest_samples": all_suggs[:8],
        "serp_count": serp_count,
        "serp_snippets": serp_snippets,
        "demand_score": score,
        "verdict": verdict,
        "reason": reason,
        "ai_verdict_done": 0,
    }


def run_thuocsi_batch_research(
    category_url: str = "https://thuocsi.vn/products?tag=VDCL",
    batch_size: int = 20,
    use_serper: bool = False,
) -> dict[str, Any]:
    """Chạy 1 đợt bốc sản phẩm Thuốc Sỉ (không trùng SKU), tự lật trang và phân tích nhu cầu từ khóa."""
    cat_spec = parse_thuocsi_category(category_url)
    cat_tag = cat_spec.get("label", "VDCL")
    safe_batch = max(1, min(int(batch_size), 100))

    print("=" * 65)
    print(f"💊 [THUỐC SỈ RESEARCH]: BẮT ĐẦU BỐC {safe_batch} SẢN PHẨM MỚI (Danh mục: {cat_tag})")
    print("=" * 65)

    seen_skus, seen_names = database.get_thuocsi_scanned_keys(category_tag=cat_tag)
    last_page = database.get_thuocsi_last_page(category_tag=cat_tag)
    start_page = max(1, last_page)

    print(f"📌 Đã quét trước đó: {len(seen_skus)} SP | Kiểm tra nhanh Trang 1-2 bắt SP mới + quét tiếp từ Trang #{start_page} (chống trùng SKU & tên SP)...")

    client = ThuocsiClient()
    pick_res = client.pick_unseen_batch(
        category_url_or_tag=category_url,
        batch_size=safe_batch,
        seen_skus=seen_skus,
        seen_names=seen_names,
        start_page=start_page,
        page_size=30,
    )

    if not pick_res.get("success"):
        err = pick_res.get("error", "Lỗi không xác định khi kết nối Thuốc Sỉ.")
        print(f"[!] LỖI BỐC SẢN PHẨM THUỐC SỈ: {err}")
        return {"success": False, "error": err}

    picked = pick_res.get("picked") or []
    total_catalog = int(pick_res.get("total_catalog") or 0)
    end_page = int(pick_res.get("last_page") or start_page)

    if not picked:
        print(f"[✓] Đã quét hết toàn bộ {len(seen_skus)}/{total_catalog} sản phẩm trong danh mục {cat_tag}!")
        return {
            "success": True,
            "processed": 0,
            "should_sell": 0,
            "consider": 0,
            "skip": 0,
            "total_catalog": total_catalog,
            "last_page": end_page,
            "category_tag": cat_tag,
            "exhausted": True,
            "message": f"Đã quét hết toàn bộ danh mục {cat_tag}!",
        }

    should_sell = 0
    consider = 0
    skip_cnt = 0
    done_cnt = 0

    for prod in picked:
        prod["category_tag"] = cat_tag
        prod["stock_status"] = prod.get("status", "")

    # Quét song song 4 luồng an toàn (tăng tốc gấp 3-4 lần: 50 SP chỉ ~18 giây)
    max_workers = min(4, max(1, len(picked)))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(evaluate_single_thuocsi_product, prod, use_serper): prod
            for prod in picked
        }
        for fut in as_completed(future_map):
            evaluated = fut.result()
            database.save_thuocsi_product(evaluated)
            done_cnt += 1

            v = evaluated["verdict"]
            if v == "NÊN BÁN":
                should_sell += 1
                icon = "🟢"
            elif v == "CÂN NHẮC":
                consider += 1
                icon = "🟡"
            else:
                skip_cnt += 1
                icon = "🔴"

            print(
                f"[{done_cnt}/{len(picked)}] {icon} {v} ({evaluated['demand_score']}/10) | "
                f"Từ khóa: '{evaluated['search_keyword']}' ({evaluated['suggest_count']} gợi ý) | "
                f"Tên gốc: {evaluated['original_name'][:55]}"
            )

    print("=" * 65)
    print(
        f"✅ HOÀN TẤT ĐỢT QUÉT THUỐC SỈ ({cat_tag}): +{len(picked)} SP mới (đến Trang #{end_page}) | "
        f"🟢 NÊN BÁN: {should_sell} | 🟡 CÂN NHẮC: {consider} | 🔴 BỎ QUA: {skip_cnt}"
    )
    print("=" * 65)

    return {
        "success": True,
        "processed": len(picked),
        "should_sell": should_sell,
        "consider": consider,
        "skip": skip_cnt,
        "total_catalog": total_catalog,
        "last_page": end_page,
        "category_tag": cat_tag,
        "exhausted": bool(pick_res.get("exhausted")),
    }
