"""
Scraping Tool Keyword - Module Soi Review Nội Bộ (0đ API Key)
Chấm Điểm Tin Cậy (0-100) cho sản phẩm Shopee & TikTok Shop:
- Tách lời chê thật trong đánh giá 1-3 sao (loại bỏ lỗi giao hàng/đóng gói)
- Gắn cờ đánh giá 5 sao bất thường (đổi quà/hoàn tiền, chữ lấy xu, trùng lặp, dồn dập)
- Tính điểm theo 4 trọng số (Chất lượng thật 40% + Độ sạch 25% + Shop 20% + Ổn định 15%) + Ngưỡng trần (Caps 49/69/74)
"""

import re
import csv
import io
import json
from collections import Counter
from typing import Any


# Từ khóa lỗi giao hàng / đóng gói (tách riêng, KHÔNG trừ vào chất lượng sản phẩm)
SHIPPING_KEYWORDS = [
    "giao hàng", "giao chậm", "giao lâu", "shipper", "shiper", "vận chuyển",
    "đóng gói", "móp hộp", "bẹp hộp", "rách vỏ", "bưu cục", "bưu tá",
    "đợi lâu", "chờ lâu", "giao nhầm địa chỉ", "hộp bị móp", "bể hộp"
]

# Từ khóa lỗi nặng (có thể kích hoạt trần điểm 49 / 69)
SEVERE_DEFECT_KEYWORDS = [
    "hàng giả", "hàng nhái", "đồ giả", "fake", "pha ke", "lừa đảo",
    "dị ứng", "kích ứng", "mẩn đỏ", "nổi mụn nặng", "phồng rộp", "ngứa rát",
    "cháy nổ", "bốc khói", "giật điện", "chập điện", "hết hạn", "quá hạn",
    "nấm mốc", "bị mốc", "ôi thiu", "có mùi thối", "hỏng ngay", "không lên nguồn",
    "chết nguồn", "rỉ sét", "gãy ngay", "vỡ nát", "không hoạt động"
]

# Nhóm lỗi sản phẩm thật (trừ điểm Chất lượng thật & gom nhóm lý do)
PRODUCT_DEFECT_GROUPS: dict[str, list[str]] = {
    "Pin yếu / nhanh hết pin": ["pin yếu", "nhanh hết pin", "pin tụt", "chai pin", "sạc không vào", "sạc lâu"],
    "Không giống mô tả / sai hàng": ["không giống hình", "khác hình", "sai mô tả", "treo đầu dê", "giao sai", "sai màu", "sai size", "thiếu hàng", "thiếu phụ kiện"],
    "Chất lượng kém / nhanh hỏng": ["kém chất lượng", "nhanh hỏng", "dùng vài ngày", "dùng được 1 lần", "ọp ẹp", "lỏng lẻo", "mỏng tang", "bung chỉ", "rách", "tróc sơn", "kêu to", "rè", "mất kết nối", "chập chờn"],
    "Không hiệu quả / mùi khó chịu": ["không hiệu quả", "không tác dụng", "không ăn thua", "mùi hắc", "mùi khó chịu", "bết rít", "khô da", "vón cục", "đóng cặn", "nhờn rít"],
    "Lỗi nặng / nghi giả / gây kích ứng": SEVERE_DEFECT_KEYWORDS,
}

# Cờ 5 sao: Đổi quà / hoàn tiền
GIFT_REFUND_KEYWORDS = [
    "đổi quà", "tặng quà", "nhận quà", "hoàn tiền", "tặng tiền", "thẻ cào",
    "phiếu đánh giá", "đánh giá 5 sao để", "đánh giá 5* để", "shop bảo đánh giá",
    "nhắn tin nhận quà", "voucher đánh giá", "tặng mã giảm giá"
]

# Cờ 5 sao: Chữ lấy xu / đối phó
COIN_PADDING_KEYWORDS = [
    "lấy xu", "nhận xu", "kiếm xu", "tính chất minh họa", "tính chất nhận xu",
    "chưa dùng nhưng", "chưa thử nhưng", "chưa sử dụng nhưng", "tạm cho 5 sao",
    "giao nhanh chưa dùng", "mua hộ nên chưa biết", "ảnh chỉ mang tính chất",
    "video chỉ mang tính chất", "đánh giá để nhận"
]


def detect_platform(url: str) -> str:
    u = (url or "").strip().lower()
    if "shopee" in u or "shp.ee" in u:
        return "Shopee"
    if "tiktok" in u:
        return "TikTok Shop"
    if "lazada" in u:
        return "Lazada"
    return "Khác"


def parse_raw_reviews(raw_text: str) -> list[dict[str, Any]]:
    """Phân tách danh sách đánh giá từ JSON, CSV hoặc văn bản copy-paste tự do (Shopee/TikTok)."""
    text = (raw_text or "").strip()
    if not text:
        return []

    # 1. Thử parse JSON list
    if text.startswith("["):
        try:
            arr = json.loads(text)
            if isinstance(arr, list):
                parsed = []
                for item in arr:
                    if isinstance(item, dict):
                        parsed.append({
                            "rating": _clamp_rating(item.get("rating", 5)),
                            "text": str(item.get("text") or item.get("comment") or item.get("content") or "").strip(),
                            "date": str(item.get("date") or "").strip(),
                        })
                return [p for p in parsed if p["text"]]
        except Exception:
            pass

    # 2. Thử parse CSV nếu dòng đầu có header quen thuộc
    first_line = text.splitlines()[0].lower()
    if "," in first_line and any(h in first_line for h in ["rating", "sao", "comment", "review", "nội dung", "text"]):
        try:
            reader = csv.DictReader(io.StringIO(text))
            parsed = []
            for row in reader:
                norm = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
                r_val = norm.get("rating") or norm.get("sao") or norm.get("star") or "5"
                t_val = norm.get("text") or norm.get("comment") or norm.get("review") or norm.get("nội dung") or norm.get("content") or ""
                d_val = norm.get("date") or norm.get("ngày") or norm.get("time") or ""
                if t_val:
                    parsed.append({
                        "rating": _clamp_rating(r_val),
                        "text": t_val,
                        "date": d_val,
                    })
            if parsed:
                return parsed
        except Exception:
            pass

    # 3. Parse text copy-paste từng dòng theo định dạng linh hoạt:
    #    - "1 sao | Pin dùng 1 tiếng đã sập nguồn"
    #    - "5* | 2026-11-28 | Giao nhanh, hình ảnh chỉ mang tính chất nhận xu"
    #    - "[2★] Giao sai màu, vỏ lỏng lẻo"
    #    - Dòng không ghi sao -> tự suy luận sao dựa trên ngữ cảnh chê/khen
    parsed = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or len(line) < 3:
            continue

        # Tìm ngày dạng YYYY-MM-DD hoặc DD/MM/YYYY
        date_str = ""
        date_match = re.search(r"(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})", line)
        if date_match:
            date_str = date_match.group(1)

        # Tìm số sao ở đầu dòng hoặc trong ngoặc
        star_match = re.match(r"^\s*[\[\(]?\s*([1-5])\s*(?:sao|★|\*|stars?)\s*[\]\)]?\s*[:|\-–]?\s*(.*)$", line, re.IGNORECASE)
        if star_match:
            rating = int(star_match.group(1))
            body = star_match.group(2).strip()
        else:
            # Nếu có dấu '|' dạng "5 | 2026-11-28 | nội dung"
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 2 and re.fullmatch(r"[1-5]", parts[0]):
                rating = int(parts[0])
                body = parts[-1]
            else:
                body = line
                rating = _infer_rating_from_text(body)

        # Gỡ ngày khỏi đầu nội dung nếu còn dính dấu ngăn cách
        if date_str:
            body = re.sub(r"^\s*" + re.escape(date_str) + r"\s*[:|\-–]?\s*", "", body).strip()

        if body:
            parsed.append({"rating": rating, "text": body, "date": date_str})

    return parsed


def _clamp_rating(val: Any) -> int:
    try:
        m = re.search(r"[1-5]", str(val))
        return int(m.group(0)) if m else 5
    except Exception:
        return 5


def _infer_rating_from_text(body: str) -> int:
    low = body.lower()
    if any(k in low for k in SEVERE_DEFECT_KEYWORDS):
        return 1
    for words in PRODUCT_DEFECT_GROUPS.values():
        if any(w in low for w in words):
            return 2
    return 5


def _normalize_for_dup(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def audit_reviews(
    product_name: str,
    raw_reviews: str | list[dict[str, Any]],
    product_url: str = "",
    is_mall: bool = False,
    shop_age_months: int | None = 12,
) -> dict[str, Any]:
    """Chạy đầy đủ thuật toán chấm Điểm Tin Cậy (0-100) và trả về kết quả + bằng chứng trích dẫn."""
    reviews = raw_reviews if isinstance(raw_reviews, list) else parse_raw_reviews(str(raw_reviews))
    total = len(reviews)
    platform = detect_platform(product_url)
    clean_name = (product_name or "").strip() or "Sản phẩm chưa đặt tên"

    if total == 0:
        return {
            "success": False,
            "error": "Không tìm thấy đánh giá hợp lệ nào. Hãy dán ít nhất 1 dòng đánh giá (vd: '1 sao | Pin yếu, dùng 30 phút sập nguồn').",
        }

    # Đếm trùng lặp trên các review 4-5 sao
    five_star_norm_counts = Counter(
        _normalize_for_dup(r["text"]) for r in reviews if r["rating"] >= 4 and len(_normalize_for_dup(r["text"])) >= 10
    )
    five_star_dates = Counter(
        r["date"] for r in reviews if r["rating"] >= 4 and r.get("date")
    )
    total_five_star_with_date = sum(five_star_dates.values())
    burst_dates = {
        d for d, cnt in five_star_dates.items()
        if cnt >= 4 and total_five_star_with_date > 0 and (cnt / total_five_star_with_date) >= 0.35
    }

    real_defect_count = 0
    shipping_count = 0
    severe_count = 0
    flagged_5star_count = 0
    flag_breakdown = Counter()
    defect_reason_counts = Counter()

    evidence_defects: list[dict[str, Any]] = []
    evidence_flagged_5star: list[dict[str, Any]] = []
    evidence_shipping: list[dict[str, Any]] = []

    for r in reviews:
        rating = _clamp_rating(r.get("rating", 5))
        body = str(r.get("text") or "").strip()
        low = body.lower()
        dt = str(r.get("date") or "").strip()

        has_shipping = any(k in low for k in SHIPPING_KEYWORDS)
        has_severe = any(k in low for k in SEVERE_DEFECT_KEYWORDS)

        matched_groups = [
            grp for grp, kws in PRODUCT_DEFECT_GROUPS.items()
            if any(k in low for k in kws)
        ]

        if rating <= 3:
            if has_severe:
                severe_count += 1
                real_defect_count += 1
                defect_reason_counts["Lỗi nặng / nghi giả / gây kích ứng"] += 1
                evidence_defects.append({"rating": rating, "tag": "Lỗi nặng", "date": dt, "quote": body})
            elif matched_groups:
                real_defect_count += 1
                for grp in matched_groups:
                    defect_reason_counts[grp] += 1
                evidence_defects.append({"rating": rating, "tag": matched_groups[0], "date": dt, "quote": body})
            elif has_shipping:
                shipping_count += 1
                evidence_shipping.append({"rating": rating, "tag": "Lỗi giao hàng", "date": dt, "quote": body})
            else:
                # 1-3 sao chê chung không phải lỗi giao hàng vẫn tính là lời chê thật
                real_defect_count += 1
                defect_reason_counts["Phản ánh chất lượng khác (1–3★)"] += 1
                evidence_defects.append({"rating": rating, "tag": "Lời chê thật", "date": dt, "quote": body})
        else:
            # 4-5 sao: kiểm tra 5 loại cờ bất thường
            flags = []
            if any(k in low for k in GIFT_REFUND_KEYWORDS):
                flags.append("Đổi quà / hoàn tiền")
                flag_breakdown["Đổi quà / hoàn tiền"] += 1
            if any(k in low for k in COIN_PADDING_KEYWORDS) or len(body) <= 8:
                flags.append("Chữ lấy xu / quá ngắn")
                flag_breakdown["Chữ lấy xu / quá ngắn"] += 1
            norm_txt = _normalize_for_dup(body)
            if len(norm_txt) >= 10 and five_star_norm_counts[norm_txt] >= 2:
                flags.append("Trùng lặp nội dung")
                flag_breakdown["Trùng lặp nội dung"] += 1
            if dt and dt in burst_dates:
                flags.append("Dồn dập bất thường")
                flag_breakdown["Dồn dập bất thường"] += 1
            if matched_groups or has_severe:
                flags.append("Sao cao nhưng chữ chê")
                flag_breakdown["Sao cao nhưng chữ chê"] += 1
                real_defect_count += 1
                if has_severe:
                    severe_count += 1
                for grp in (matched_groups or ["Lỗi nặng / nghi giả / gây kích ứng"]):
                    defect_reason_counts[grp] += 1

            if flags:
                flagged_5star_count += 1
                evidence_flagged_5star.append({
                    "rating": rating,
                    "tag": " · ".join(flags[:2]),
                    "date": dt,
                    "quote": body,
                })

    # ==========================================================================
    # TÍNH 4 THÀNH PHẦN ĐIỂM (CHẤT LƯỢNG 40% + ĐỘ SẠCH 25% + SHOP 20% + ỔN ĐỊNH 15%)
    # ==========================================================================
    defect_ratio = real_defect_count / total
    severe_ratio = severe_count / total
    quality_score = max(0.0, min(100.0, round(100.0 - (defect_ratio * 150.0) - (severe_ratio * 120.0), 1)))

    total_high_stars = max(1, sum(1 for r in reviews if r["rating"] >= 4))
    flagged_ratio = flagged_5star_count / total_high_stars
    cleanliness_score = max(0.0, min(100.0, round(100.0 - (flagged_ratio * 130.0), 1)))

    # Thành phần Shop (20%)
    if shop_age_months is None or shop_age_months < 0:
        shop_score = 75.0 if is_mall else 50.0
    elif shop_age_months >= 12:
        shop_score = 100.0 if is_mall else 82.0
    elif shop_age_months >= 6:
        shop_score = 85.0 if is_mall else 65.0
    else:
        shop_score = 70.0 if is_mall else 45.0

    # Thành phần Ổn định (15%)
    burst_penalty = 35.0 if burst_dates else 0.0
    stability_score = max(0.0, min(100.0, round(85.0 - burst_penalty - (defect_ratio * 40.0), 1)))

    weighted_score = (
        quality_score * 0.40
        + cleanliness_score * 0.25
        + shop_score * 0.20
        + stability_score * 0.15
    )

    # Áp dụng Ngưỡng trần (Caps theo chuẩn Soi Review v0.7)
    applied_caps: list[str] = []
    final_score = weighted_score

    if severe_count >= 3:
        if severe_ratio >= 0.01:
            final_score = min(final_score, 49.0)
            applied_caps.append(f"Trần 49đ: Có {severe_count} báo cáo Lỗi nặng (≥ 1% người mua)")
        else:
            final_score = min(final_score, 69.0)
            applied_caps.append(f"Trần 69đ: Có {severe_count} báo cáo Lỗi nặng")

    top_defect_count = defect_reason_counts.most_common(1)[0][1] if defect_reason_counts else 0
    if top_defect_count >= 5:
        top_defect_name = defect_reason_counts.most_common(1)[0][0]
        final_score = min(final_score, 74.0)
        applied_caps.append(f"Trần 74đ: Lỗi lặp '{top_defect_name}' xuất hiện {top_defect_count} lần")

    final_score_int = int(round(max(0.0, min(100.0, final_score))))

    # Phân tầng màu sắc
    is_low_sample = total < 20
    if final_score_int >= 75:
        tier = "green"
        tier_label = "Xanh · Yên tâm"
    elif final_score_int >= 50:
        tier = "yellow"
        tier_label = "Vàng · Cân nhắc"
    else:
        tier = "red"
        tier_label = "Đỏ · Rủi ro cao"

    if is_low_sample:
        tier_label += f" (Mẫu nhỏ: {total} review)"

    # Tổng hợp Top lý do chính
    top_reasons = []
    for reason, cnt in defect_reason_counts.most_common(4):
        top_reasons.append({"type": "defect", "label": reason, "count": cnt})
    for flag_name, cnt in flag_breakdown.most_common(3):
        top_reasons.append({"type": "flag", "label": f"Cờ 5★: {flag_name}", "count": cnt})
    if shipping_count > 0:
        top_reasons.append({"type": "shipping", "label": "Lỗi giao hàng/đóng gói (tách riêng, không trừ điểm)", "count": shipping_count})

    return {
        "success": True,
        "product_name": clean_name,
        "product_url": (product_url or "").strip(),
        "platform": platform,
        "trust_score": final_score_int,
        "tier": tier,
        "tier_label": tier_label,
        "is_low_sample": is_low_sample,
        "applied_caps": applied_caps,
        "components": {
            "quality": quality_score,
            "cleanliness": cleanliness_score,
            "shop": shop_score,
            "stability": stability_score,
        },
        "stats": {
            "total_reviews": total,
            "real_defect_count": real_defect_count,
            "severe_count": severe_count,
            "shipping_count": shipping_count,
            "flagged_5star_count": flagged_5star_count,
            "flag_breakdown": dict(flag_breakdown),
        },
        "top_reasons": top_reasons[:6],
        "evidence": {
            "defects": evidence_defects[:10],
            "flagged_5star": evidence_flagged_5star[:10],
            "shipping": evidence_shipping[:5],
        },
    }


SAMPLE_REVIEWS_TEXT = """1 sao | 2026-11-25 | Pin yếu kinh khủng, dùng chưa được 1 tiếng đã sập nguồn, thất vọng
1 sao | 2026-11-26 | Hàng giả nhé mọi người, âm thanh rè và không lên nguồn sau 2 ngày
2 sao | 2026-11-26 | Không giống hình, vỏ nhựa lỏng lẻo ọp ẹp, pin tụt rất nhanh
2 sao | 2026-11-27 | Giao hàng chậm quá, hộp bị móp méo hết cả góc
1 sao | 2026-11-27 | Chập chờn mất kết nối liên tục, pin yếu lắm không như quảng cáo
1 sao | 2026-11-28 | Sạc không vào pin, hàng nhái kém chất lượng
3 sao | 2026-11-28 | Shipper giao lâu, đóng gói sơ sài nhưng sản phẩm tạm ổn
5 sao | 2026-11-28 | Sản phẩm tốt lắm shop bảo đánh giá 5 sao để nhận quà tặng
5 sao | 2026-11-28 | Hình ảnh chỉ mang tính chất nhận xu, chưa dùng nhưng tạm cho 5 sao
5 sao | 2026-11-28 | Giao hàng nhanh đóng gói đẹp sản phẩm rất tốt nên mua nha mọi người
5 sao | 2026-11-28 | Giao hàng nhanh đóng gói đẹp sản phẩm rất tốt nên mua nha mọi người
5 sao | 2026-11-28 | Tốt, đánh giá để nhận quà hoàn tiền từ shop
5 sao | 2026-11-29 | Dùng ổn trong tầm giá, đeo êm tai, kết nối nhanh với iPhone
5 sao | 2026-11-29 | Âm bass ấm, dùng 4 ngày vẫn còn pin, rất đáng tiền"""
