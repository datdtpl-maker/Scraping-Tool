"""
Thuocsi.vn (Buymed) Real-Time API Client
- Đăng nhập chính thức qua /backend/core/account/v1/authentication
- Tự động đăng nhập lại (auto-relogin) khi token hết hạn hoặc bị out phiên (401/403)
- Bốc sản phẩm theo danh mục (mặc định tag=VDCL Thực phẩm chức năng), tự lật trang 1 -> 2 -> 3...
  và bỏ qua 100% sản phẩm (SKU) đã quét trước đó.
"""

import re
import time
import urllib.parse
from typing import Any

import requests
import config

AUTH_URL = "https://thuocsi.vn/backend/core/account/v1/authentication"
SEARCH_URL = "https://thuocsi.vn/backend/marketplace/frontend-apis/v2/search/fuzzy/lite"

BASE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": "https://thuocsi.vn",
    "Referer": "https://thuocsi.vn/products?tag=VDCL",
}


def parse_thuocsi_category(url_or_tag: str) -> dict[str, str]:
    """Tách tag hoặc category từ URL Thuốc Sỉ (vd: https://thuocsi.vn/products?tag=VDCL -> {'tag': 'VDCL'})."""
    raw = (url_or_tag or "").strip()
    if not raw:
        return {"tag": "VDCL", "label": "VDCL"}

    if raw.startswith("http"):
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("tag"):
            val = qs["tag"][0].strip()
            return {"tag": val, "label": val}
        if qs.get("category"):
            val = qs["category"][0].strip()
            return {"category": val, "label": val}
        if qs.get("q"):
            val = qs["q"][0].strip()
            return {"q": val, "label": val}
        return {"tag": "VDCL", "label": "VDCL"}

    # Nếu admin chỉ nhập thẳng mã tag như "VDCL"
    clean = re.sub(r"[^A-Za-z0-9_-]", "", raw) or "VDCL"
    return {"tag": clean, "label": clean}


class ThuocsiClient:
    """Client làm việc trực tiếp với API Thuocsi.vn kèm cơ chế tự động login lại khi bị out."""

    def __init__(self, username: str = "", password: str = "", token: str = ""):
        self.username = (username or getattr(config, "THUOCSI_USERNAME", "")).strip()
        self.password = (password or getattr(config, "THUOCSI_PASSWORD", "")).strip()
        self.token = (token or getattr(config, "THUOCSI_TOKEN", "")).strip()
        self.session = requests.Session()
        self.session.headers.update(BASE_HEADERS)

    def _auth_headers(self) -> dict[str, str]:
        h = dict(BASE_HEADERS)
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def login(self, username: str = "", password: str = "") -> dict[str, Any]:
        """Đăng nhập vào Thuocsi.vn và lưu bearerToken cục bộ."""
        u = (username or self.username).strip()
        p = (password or self.password).strip()
        if not u or not p:
            return {"success": False, "error": "Chưa nhập tài khoản hoặc mật khẩu Thuốc Sỉ."}

        payload = {
            "username": u,
            "password": p,
            "type": "CUSTOMER",
            "deviceId": "scraping-tool-keyword-01",
        }
        try:
            resp = self.session.post(AUTH_URL, json=payload, headers=BASE_HEADERS, timeout=15)
            data = resp.json()
        except Exception as exc:
            return {"success": False, "error": f"Lỗi kết nối đăng nhập Thuốc Sỉ: {exc}"}

        if resp.status_code == 200 and data.get("status") == "OK" and data.get("data"):
            item = data["data"][0]
            token = str(item.get("bearerToken") or "").strip()
            if not token:
                return {"success": False, "error": "Thuốc Sỉ không trả về bearerToken."}
            self.username = u
            self.password = p
            self.token = token
            config.save_thuocsi_config(username=u, password=p, token=token)
            return {
                "success": True,
                "username": u,
                "expired_time": item.get("expiredTime", ""),
                "message": "Đăng nhập Thuốc Sỉ thành công!",
            }

        return {
            "success": False,
            "error": data.get("message") or f"Đăng nhập thất bại (HTTP {resp.status_code}).",
        }

    def ensure_logged_in(self) -> tuple[bool, str]:
        """Đảm bảo đã có token hợp lệ; nếu chưa có thì tự động login."""
        if self.token:
            return True, "OK"
        res = self.login()
        return bool(res.get("success")), str(res.get("error") or res.get("message") or "")

    def fetch_products_page(
        self,
        category_spec: dict[str, str],
        page: int = 1,
        page_size: int = 30,
        retry_on_auth_error: bool = True,
    ) -> dict[str, Any]:
        """Lấy đúng 1 trang sản phẩm từ Thuốc Sỉ theo thời gian thực. Tự động login lại nếu phiên bị out."""
        ok, err = self.ensure_logged_in()
        if not ok:
            return {"success": False, "error": err, "items": [], "total": 0}

        offset = max(0, (int(page) - 1) * int(page_size))
        flt: dict[str, Any] = {}
        if category_spec.get("tag"):
            flt["tag"] = category_spec["tag"]
        if category_spec.get("category"):
            flt["category"] = category_spec["category"]

        payload: dict[str, Any] = {
            "filter": flt,
            "limit": int(page_size),
            "offset": offset,
            "getTotal": True,
        }
        if category_spec.get("q"):
            payload["text"] = category_spec["q"]

        try:
            resp = self.session.post(SEARCH_URL, json=payload, headers=self._auth_headers(), timeout=18)
        except Exception as exc:
            return {"success": False, "error": f"Lỗi kết nối API Thuốc Sỉ: {exc}", "items": [], "total": 0}

        # Kiểm tra bị out phiên / hết hạn token -> TỰ ĐỘNG ĐĂNG NHẬP LẠI
        need_relogin = resp.status_code in (401, 403)
        data: dict[str, Any] = {}
        try:
            data = resp.json()
        except Exception:
            pass

        err_code = str(data.get("errorCode") or data.get("status") or "").upper()
        if not need_relogin and any(k in err_code for k in ("UNAUTHORIZED", "INVALID_TOKEN", "TOKEN_EXPIRED", "FORBIDDEN")):
            need_relogin = True

        if need_relogin and retry_on_auth_error:
            print("🔄 [THUOCSI AUTO-RELOGIN]: Phiên đăng nhập hết hạn, đang tự động đăng nhập lại...")
            self.token = ""
            login_res = self.login()
            if login_res.get("success"):
                print("[✓] Tự động đăng nhập lại Thuốc Sỉ thành công! Đang lấy lại dữ liệu...")
                return self.fetch_products_page(
                    category_spec=category_spec,
                    page=page,
                    page_size=page_size,
                    retry_on_auth_error=False,
                )
            return {
                "success": False,
                "error": f"Tự động đăng nhập lại thất bại: {login_res.get('error')}",
                "items": [],
                "total": 0,
            }

        if resp.status_code != 200 or data.get("status") not in ("OK", "NOT_FOUND"):
            return {
                "success": False,
                "error": data.get("message") or f"API Thuốc Sỉ trả mã HTTP {resp.status_code}",
                "items": [],
                "total": 0,
            }

        raw_items = data.get("data") or []
        total = int(data.get("total") or 0)
        normalized = []
        for it in raw_items:
            sku = str(it.get("sku") or it.get("itemCode") or it.get("productID") or "").strip()
            name = str(it.get("name") or "").strip()
            if not sku or not name:
                continue
            slug = str(it.get("slug") or "").strip()
            seller = (it.get("sellerInfo") or {}).get("sellerName") or ""
            normalized.append({
                "sku": sku,
                "product_id": int(it.get("productID") or 0),
                "original_name": name,
                "slug": slug,
                "product_url": f"https://thuocsi.vn/product/{slug}" if slug else "https://thuocsi.vn/products?tag=VDCL",
                "seller_name": str(seller).strip(),
                "image_url": str(it.get("imageUrl") or "").strip(),
                "status": str(it.get("status") or "").strip(),
                "page_number": int(page),
            })

        return {
            "success": True,
            "items": normalized,
            "total": total,
            "page": int(page),
        }

    def pick_unseen_batch(
        self,
        category_url_or_tag: str,
        batch_size: int,
        seen_skus: set[str],
        seen_names: set[str] | None = None,
        start_page: int = 1,
        page_size: int = 30,
    ) -> dict[str, Any]:
        """Bốc đúng `batch_size` sản phẩm MỚI CHƯA TỪNG QUÉT (chống trùng cả SKU lẫn tên gốc giữa nhiều NCC).
        Luôn quét nhanh Trang 1-2 trước để tự động bắt mọi sản phẩm MỚI vừa lên kệ Thuốc Sỉ, sau đó nhảy tiếp sang trang đang dở."""
        cat_spec = parse_thuocsi_category(category_url_or_tag)
        picked: list[dict[str, Any]] = []
        local_seen_skus = set(seen_skus)
        local_seen_names = set(seen_names or set())
        resume_page = max(1, int(start_page))
        total_catalog = 0
        pages_scanned = 0
        max_pages_safety = 300

        # Tạo thứ tự trang thông minh: luôn kiểm tra Trang 1 & 2 trước (bắt SP mới lên Thuốc Sỉ), sau đó tiếp tục từ resume_page
        pages_to_visit: list[int] = []
        if resume_page > 2:
            pages_to_visit.extend([1, 2])
        elif resume_page == 2:
            pages_to_visit.append(1)

        current_tail_page = resume_page

        while len(picked) < int(batch_size) and pages_scanned < max_pages_safety:
            if pages_to_visit:
                current_page = pages_to_visit.pop(0)
                is_fresh_check = True
            else:
                current_page = current_tail_page
                current_tail_page += 1
                is_fresh_check = False

            page_res = self.fetch_products_page(cat_spec, page=current_page, page_size=page_size)
            if not page_res.get("success"):
                if picked:
                    break
                return {
                    "success": False,
                    "error": page_res.get("error", "Không thể lấy danh sách sản phẩm từ Thuốc Sỉ."),
                    "picked": [],
                    "total_catalog": total_catalog,
                    "last_page": current_page,
                    "category_tag": cat_spec.get("label", "VDCL"),
                }

            total_catalog = max(total_catalog, int(page_res.get("total") or 0))
            items = page_res.get("items") or []
            pages_scanned += 1

            if not items:
                if is_fresh_check:
                    continue
                break

            new_on_page = 0
            for item in items:
                norm_name = re.sub(r"\s+", " ", item["original_name"].strip().lower())
                if item["sku"] in local_seen_skus or norm_name in local_seen_names:
                    continue
                local_seen_skus.add(item["sku"])
                local_seen_names.add(norm_name)
                picked.append(item)
                new_on_page += 1
                if len(picked) >= int(batch_size):
                    break

            tag_note = " (Kiểm tra SP mới lên kệ)" if is_fresh_check else ""
            print(
                f"📦 [THUOCSI TRANG {current_page}]{tag_note}: Lấy {len(items)} SP | "
                f"Mới chưa trùng: +{new_on_page} | Đã gom: {len(picked)}/{batch_size} (Tổng danh mục: {total_catalog:,})"
            )

            if len(picked) >= int(batch_size):
                break

            if not is_fresh_check and total_catalog > 0 and (current_page * page_size) >= total_catalog:
                break

            time.sleep(0.18)

        return {
            "success": True,
            "picked": picked,
            "total_catalog": total_catalog,
            "last_page": max(resume_page, current_tail_page - 1),
            "category_tag": cat_spec.get("label", "VDCL"),
            "exhausted": len(picked) < int(batch_size),
        }
