# 🚀 Scraping Tool Keyword — AI-Native Keyword, Review & Thuocsi.vn Intelligence Platform

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Uvicorn-009688.svg)](https://fastapi.tiangolo.com/)
[![MCP](https://img.shields.io/badge/MCP-2.0%20Streamable%20HTTP-10b981.svg)](https://modelcontextprotocol.io/)
[![Storage](https://img.shields.io/badge/Database-SQLite%20WAL-0f172a.svg)](https://www.sqlite.org/)
[![AI Cost](https://img.shields.io/badge/AI%20API%20Key-0%C4%91%20(Antigravity%20MCP)-f59e0b.svg)](#)

Hệ thống nghiên cứu thị trường & đãi vàng sản phẩm toàn diện chạy **100% cục bộ / mạng LAN 24/7**, tích hợp **MCP Endpoint chuẩn 2.0 (Streamable HTTP)** cho phép nhiều máy tính chạy **Antigravity IDE** cùng kết nối phân tích dữ liệu với **0đ chi phí AI API Key**.

---

## 🏛️ Kiến Trúc Hệ Thống

```mermaid
flowchart LR
    A["Trình duyệt LAN / Desktop<br/>(5 Tab Nghiệp Vụ)"] <--> B["FastAPI Web Server<br/>(web_server.py :8080)"]
    C["Chrome Extension v1.3<br/>(Shopee & TikTok Shop)"] -->|POST /api/review-ingest| B
    D["Antigravity IDE (Đa máy)<br/>(MCP Client)"] <-->|Streamable HTTP /mcp| E["MCP Server 2.0<br/>(mcp_server.py)"]
    B <--> E
    B <--> F[("SQLite WAL<br/>product_opportunities.db")]
    E <--> F
    G["24/7 Watchdog<br/>(service_watchdog.py)"] -->|Ping Web + MCP| B
    B --> H["Nguồn dữ liệu Realtime<br/>Google Trends • Suggest A-Z<br/>Serper.dev • Thuocsi.vn API"]
```

---

## ✨ 6 Phân Hệ Tính Năng Cốt Lõi

### 1. 🔥 Tab Trending — Bắt Xu Hướng Google Trends VN & Lọc Đa Ngành
- Thu thập xu hướng thực tế tại Việt Nam (`trends.google.com/trending?geo=VN`) theo bộ lọc Volume và khung thời gian.
- **Quản lý Chủ đề / Ngành hàng động** (Thêm / Sửa / Xóa trực tiếp trên Web hoặc từ xa qua MCP, giao diện tự động đồng bộ mỗi 5 giây).
- Tầng 2 (`pipeline/filter_engine.py`) tối ưu batch SQLite (`executemany`, lọc >1.400 từ khóa trong < 1 giây), chặn thương hiệu bán lẻ lớn và chặn lọt từ khóa rác.

### 2. 🔎 Tab Từ Khóa — Đào Sâu Ngách (Alphabet Soup A–Z & Geo-Filter)
- Mở rộng đa chiều từ 1 từ khóa hạt giống: **Serper.dev Organic + Related Searches + PAA + Google Suggest Matrix A–Z**.
- Hỗ trợ siết địa phương mục tiêu (Geo-Filter), tự động loại bỏ các tỉnh thành đối thủ.
- Đẩy dữ liệu đã làm sạch vào hàng đợi `pending_ai_queue` để Antigravity IDE thẩm định với **0đ API Key**.

### 3. 💎 Tab Kho Vàng — Lưu Trữ & Sàng Lọc Cơ Hội Kinh Doanh
- Phân loại rõ ràng theo thang điểm **1.0 – 10.0** (ngưỡng Vàng `>= 7.0`) và Ý định tìm kiếm (`TRANSACTIONAL` / `COMMERCIAL` / `INFORMATIONAL`).
- Tìm kiếm nhanh, lọc theo chủ đề / đợt quét / ngưỡng điểm, copy toàn bộ TXT và xuất báo cáo **Excel / CSV** tải thẳng về máy trạm LAN.

### 4. 🛡️ Tab Soi Review + Chrome Extension `v1.3` (Shopee & TikTok Shop)
- **Extension Chrome nội bộ (`chrome_extension/`)**: Tải 1-Click ngay trên Web (`/api/download-chrome-extension`), tự bấm lọc đủ **5 mức sao (`1★–5★`)** và tự lật đa trang (`5 / 10 / 25 trang/mức`) ngay trên phiên Chrome đã đăng nhập (không bị chặn bot, tự lọc bỏ `Phản Hồi Của Người Bán` & `Similar Product Ratings`).
- **Chấm Điểm Tin Cậy (0–100)** (`pipeline/review_auditor.py`):
  - 4 trọng số: `Chất lượng thật (40%)` + `Độ sạch 5★ (25%)` + `Uy tín Shop (20%)` + `Ổn định (15%)` + Ngưỡng trần rủi ro (`49 / 69 / 74`).
  - Tách riêng **Lời chê thật (1–3★ lỗi sản phẩm)** vs **Lỗi giao hàng/đóng gói** (không trừ oan).
  - Bộ chặn phủ định tiếng Việt (`k kích ứng`, `ko nóng rát hay kích ứng`, `giảm dị ứng`) tránh báo giả.
  - Gắn 5 loại cờ 5★ bất thường: `Đổi quà / hoàn tiền`, `Chữ lấy xu / quá ngắn`, `Trùng lặp nội dung`, `Dồn dập bất thường`, `Sao cao nhưng chữ chê`.
- **Thẻ Chiến Lược Reup AI qua MCP**: Phân tích trực tiếp trên tên sản phẩm & review tốt/xấu ➔ xuất **Điểm mạnh cần giữ**, **Nỗi đau đối thủ cần khắc phục**, **Định vị bản Reup + 3 góc Hook** và chốt kèo `🟢 NÊN LÀM` / `🟡 CÂN NHẮC` / `🔴 KHÔNG NÊN LÀM`.

### 5. 💊 Tab Thuốc Sỉ — Nghiên Cứu Từ Khóa Sản Phẩm Thực Phẩm Chức Năng (`thuocsi.vn`)
- Kết nối trực tiếp **API chính thức của Thuốc Sỉ** (`/backend/core/account/v1/authentication` & `/marketplace/frontend-apis/v2/search/fuzzy/lite`) cho danh mục **Thực Phẩm Chức Năng (`tag=VDCL`, 7.400+ sản phẩm)**.
- **Tự động đăng nhập lại (Auto-Relogin)**: Khi phiên hết hạn (`401/403`), hệ thống tự login lại ngầm và quét tiếp không gián đoạn.
- **Bốc theo số lượng chọn (`10 / 20 / 30 / 50 / 100 SP/đợt`) & chống trùng tuyệt đối**:
  - Cộng dồn vĩnh viễn vào SQLite, lọc trùng kép theo cả **`SKU`** lẫn **`Tên gốc sản phẩm`** (tránh trùng khi nhiều nhà cung cấp cùng bán 1 món).
  - Tự lật trang `1 ➔ 2 ➔ 3...` và luôn liếc nhanh Trang 1–2 trước để **tự bắt mọi sản phẩm mới vừa lên kệ Thuốc Sỉ**.
- **Quét song song 4 luồng (`ThreadPoolExecutor`)**: Tự rút gọn tên gốc Thuốc Sỉ ra từ khóa thương hiệu/sản phẩm lõi, đo sức nóng qua Google Suggest VN (0đ) + tùy chọn Serper SERP.
- **Giao diện bảng chuyên nghiệp 5 cột**: Ảnh thật sản phẩm, nhãn trạng thái kho (`Hết hàng` / `Giới hạn SL`), phân trang `50 SP/trang`, nút **⭐ Chọn bán / ✅ Đã chọn**, lọc theo pill và xuất CSV riêng danh sách đã chọn kèm **Tên gốc Thuốc Sỉ**.

### 6. 🔌 MCP Endpoint 2.0 Đa Máy (0đ AI API Key)
- Mở cổng Streamable HTTP tại `http://<LAN_IP>:8080/mcp` kèm nút tải file **`Ket_Noi_Antigravity.bat` (1-Click)** trong Tab **⚙️ Cài Đặt**.
- Tích hợp sẵn cơ chế chống lỗi đa máy:
  - **Queue Claim & Lease 10 phút**: Khóa độc quyền batch đang phân tích để 2 máy không làm trùng việc; tự nhả về `pending` nếu máy trạm rớt mạng.
  - **Tự kế thừa Metadata & chuẩn hóa số bẩn** + tự retry 3 lần khi SQLite bận.
  - **Nhật ký kiểm toán xoay vòng (`mcp_audit.log`)**.

---

## 🛠️ Danh Sách 11 Công Cụ MCP (`mcp_server.py`)

| STT | Tên Tool MCP | Chức Năng |
| :---: | :--- | :--- |
| 1 | `hunter_get_system_overview` | Đọc sâu toàn bộ chỉ số SQLite, hàng đợi, chủ đề và trạng thái server |
| 2 | `hunter_fetch_pending_batch` | Nhận độc quyền batch từ khóa chờ AI (kèm khóa 10 phút chống trùng đa máy) |
| 3 | `hunter_submit_evaluations` | Lưu điểm cơ hội (1–10), Intent, tóm tắt AI vào Kho Vàng (tự kế thừa metadata) |
| 4 | `hunter_query_gold_vault` | Tra cứu sâu Kho Vàng theo điểm, chủ đề, ý định mua hàng |
| 5 | `hunter_trigger_niche_harvest` | Kích hoạt cào ngách A–Z từ xa (giới hạn 2 luồng song song chống 429) |
| 6 | `hunter_manage_topics` | Thêm / Sửa / Xóa / Liệt kê chủ đề nghiên cứu (tự đồng bộ Web sau 5s) |
| 7 | `hunter_audit_reviews` | Chấm Điểm Tin Cậy (0–100) cho review Shopee/TikTok và lưu SQLite |
| 8 | `hunter_query_review_audits` | Đọc bản Soi Review kèm trích dẫn Khen thật / Chê thật để phân tích nỗi đau |
| 9 | `hunter_submit_review_strategy` | Lưu Thẻ Chiến Lược Reup AI (Điểm mạnh, Khắc phục, Chốt kèo, Góc Hook) |
| 10 | `hunter_trigger_thuocsi_batch` | Kích hoạt máy chủ bốc thêm `N` sản phẩm Thuốc Sỉ TPCN mới trực tiếp từ IDE |
| 11 | `hunter_query_thuocsi_products` & `hunter_submit_thuocsi_verdicts` | Đọc danh sách SP Thuốc Sỉ chưa duyệt và ghi kết luận `NÊN BÁN / CÂN NHẮC / BỎ QUA` |

---

## 📁 Cấu Trúc Dự Án

```text
Scraping-Tool/
├── app.py                        # Giao diện Web Pro (5 Tab) + Backend RPC handler (WebviewAPI)
├── web_server.py                 # FastAPI LAN Server (:8080), mount MCP /mcp, CORS review-ingest & tải ZIP/BAT
├── mcp_server.py                 # MCP Server 2.0 (Streamable HTTP & Stdio) — 11 tools + tri thức nghiệp vụ
├── database.py                   # SQLite WAL: raw_keywords, product_opportunities, pending_ai_queue,
│                                 # research_topics, review_audits, thuocsi_products
├── config.py                     # Quản lý cấu hình cục bộ (AppData settings.json & .env)
├── service_watchdog.py           # Watchdog 24/7 giám sát kép Web (/api/health) + MCP (POST /mcp), log xoay vòng 1MB
├── manage_service.py             # Đăng ký chạy ngầm 24/7 (Registry + Startup + Windows Task Scheduler)
├── main.py                       # CLI runner cho các tác vụ pipeline
├── pipeline/
│   ├── deep_search_engine.py     # Đào sâu từ khóa SERP + Suggest A–Z + Geo-Filter
│   ├── filter_engine.py          # Lọc Tầng 2 tối ưu batch SQLite + Blacklist
│   ├── serp_fetcher.py           # Trích xuất Top SERP qua Serper.dev
│   ├── review_auditor.py         # Động cơ chấm Điểm Tin Cậy 0–100 (Shopee & TikTok Shop)
│   ├── thuocsi_researcher.py     # Nghiên cứu từ khóa sản phẩm Thuốc Sỉ đa luồng (4 workers)
│   └── gemini_analyzer.py        # Bộ điều phối hàng đợi AI / Heuristic fallback
├── scrapers/
│   ├── seed_generator.py         # Cào Google Trends VN & ma trận gợi ý
│   ├── thuocsi_client.py         # Client API Thuocsi.vn + Auto-Relogin + lật trang chống trùng kép
│   └── dataforseo_client.py      # Tích hợp mở rộng DataForSEO (tùy chọn)
├── chrome_extension/             # Chrome Extension v1.3 (hút full 1★–5★ đa trang Shopee & TikTok Shop)
│   ├── manifest.json
│   ├── popup.html
│   └── popup.js
└── *.bat / run_hidden.vbs        # Bộ script khởi động nhanh LAN, chạy ngầm 24/7, mở tường lửa & IP tĩnh
```

---

## ⚙️ Cài Đặt & Vận Hành Nhanh

### 1. Yêu cầu môi trường
- **Python 3.10+** (Windows 10/11).
- Cài đặt các thư viện cần thiết:
  ```powershell
  pip install fastapi uvicorn pydantic requests beautifulsoup4 python-dotenv psutil mcp
  ```

### 2. Chạy Web LAN & MCP Server 24/7
- **Chạy ngầm 24/7 tự khởi động cùng Windows (Khuyên dùng)**:
  - Nhấp đúp `Bat_Chay_Ngam_24_7.bat` hoặc chạy:
    ```powershell
    python manage_service.py start
    ```
  - Kiểm tra trạng thái: `python manage_service.py status` (hoặc `Kiem_Tra_Trang_Thai.bat`).
- **Chạy thủ công để debug**:
  ```powershell
  python web_server.py --host 0.0.0.0 --port 8080
  ```
- Truy cập giao diện Web từ máy chủ hoặc bất kỳ máy nào chung mạng LAN:
  - `http://localhost:8080` hoặc `http://<IP_LAN_MAY_CHU>:8080`
  - Endpoint MCP: `http://<IP_LAN_MAY_CHU>:8080/mcp`

### 3. Kết nối Antigravity IDE trên máy tính khác (1-Click)
1. Mở Web Tool trên máy trạm ➔ Tab **⚙️ Cài Đặt** ➔ bấm **⚡ Tải File 1-Click Kết Nối (.bat)**.
2. Click đúp `Ket_Noi_Antigravity.bat` để tự động cấu hình `~/.gemini/config/mcp_config.json`.
3. Mở lại Antigravity (hoặc Refresh MCP Servers) là toàn bộ 11 công cụ `keyword-hunter` sẵn sàng.

### 4. Cài Chrome Extension `v1.3` (Soi Review Shopee & TikTok Shop)
1. Vào Tab **🛡️ Soi Review** ➔ bấm **🧩 Tải Extension Chrome (.zip)** (hoặc dùng trực tiếp thư mục `chrome_extension/`).
2. Giải nén ➔ mở `chrome://extensions/` ➔ bật **Developer mode** ➔ **Load unpacked** chọn thư mục `SoiReview_Extension`.
3. Mở trang sản phẩm Shopee/TikTok ➔ bấm icon **🛡️ Soi Review v1.3** ➔ chọn số trang ➔ bấm **🚀 HÚT FULL 1★–5★ & CHẤM ĐIỂM NGAY**.

---

## 🔒 Bảo Mật & Lưu Trữ Dữ Liệu

- Toàn bộ dữ liệu nghiệp vụ lưu cục bộ tại `product_opportunities.db` (chế độ **SQLite WAL**).
- Thông tin nhạy cảm (`SERPER_API_KEY`, tài khoản & token `thuocsi.vn`) được lưu riêng tại `%APPDATA%\DermKeywordHunter\settings.json` và `.env` — đã được chặn hoàn toàn trong `.gitignore`, **không bao giờ đẩy lên GitHub**.
- Không yêu cầu bất kỳ API Key AI trả phí nào (Gemini / OpenAI / Claude).
