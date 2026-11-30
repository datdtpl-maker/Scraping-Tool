document.addEventListener("DOMContentLoaded", () => {
  const serverInput = document.getElementById("serverUrl");
  const btn = document.getElementById("btnScan");
  const statusEl = document.getElementById("status");

  chrome.storage.local.get(["serverUrl"], (res) => {
    if (res.serverUrl) serverInput.value = res.serverUrl;
  });

  btn.addEventListener("click", async () => {
    const serverUrl = (serverInput.value || "http://192.168.1.67:8080").replace(/\/+$/, "");
    chrome.storage.local.set({ serverUrl });
    btn.disabled = true;
    statusEl.textContent = "⏳ Đang hút 100% review thật từ trang hiện tại...";

    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.id) throw new Error("Không tìm thấy tab đang mở.");

      const [{ result: scraped }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: async () => {
          const url = location.href;
          const title = (document.querySelector("h1")?.innerText || document.title.split("|")[0] || "").trim();
          const isMall = /shopee mall|chính hãng|mall/i.test((document.body.innerText || "").slice(0, 2000));

          const reviews = [];
          const seen = new Set();

          const pushReview = (rating, text, dateStr = "") => {
            const clean = String(text || "").replace(/\s+/g, " ").trim();
            if (clean.length < 3) return;
            const key = `${rating}|${clean.toLowerCase()}`;
            if (seen.has(key)) return;
            seen.add(key);
            reviews.push({
              rating: Math.min(5, Math.max(1, Number(rating) || 5)),
              text: clean.slice(0, 600),
              date: dateStr || ""
            });
          };

          // ===================================================================
          // CÁCH 1 (ƯU TIÊN): Gọi trực tiếp API Shopee ngay trong phiên đăng nhập Chrome
          // Lấy cả 1-3 sao (soi lỗi thật) lẫn 5 sao (soi seeding) — không phụ thuộc CSS class!
          // ===================================================================
          if (location.hostname.includes("shopee")) {
            const mI = url.match(/-i\.(\d+)\.(\d+)/) || url.match(/\/product\/(\d+)\/(\d+)/);
            if (mI) {
              const shopid = mI[1];
              const itemid = mI[2];
              // Lấy trộn: tất cả (type=0) + 1 sao (type=1) + 2 sao (type=2) + 3 sao (type=3)
              const types = [0, 1, 2, 3];
              for (const t of types) {
                try {
                  const apiUrl = `https://shopee.vn/api/v2/item/get_ratings?filter=0&flag=1&itemid=${itemid}&limit=30&offset=0&shopid=${shopid}&type=${t}`;
                  const resp = await fetch(apiUrl, { credentials: "include" });
                  if (!resp.ok) continue;
                  const json = await resp.json();
                  const list = (json && json.data && json.data.ratings) || [];
                  for (const r of list) {
                    const cmt = (r.comment || "").trim();
                    if (!cmt) continue;
                    const dt = r.ctime ? new Date(r.ctime * 1000).toISOString().slice(0, 10) : "";
                    pushReview(r.rating_star || 5, cmt, dt);
                  }
                } catch (_) {}
              }
            }
          }

          // ===================================================================
          // CÁCH 2 (FALLBACK ĐA NỀN TẢNG — MIỄN NHIỄM ĐỔI CSS CLASS):
          // Dò theo cấu trúc ngày giờ review (YYYY-MM-DD HH:MM) & khối đánh giá trên màn hình
          // ===================================================================
          if (reviews.length === 0) {
            const dateRegex = /(\d{4}-\d{2}-\d{2})(?:\s+\d{2}:\d{2})?/;
            const allDivs = Array.from(document.querySelectorAll("div, section, article, li"));
            const dateAnchors = allDivs.filter((el) => {
              if (el.children.length > 3) return false;
              const txt = (el.innerText || "").trim();
              return txt.length >= 10 && txt.length <= 140 && dateRegex.test(txt);
            });

            for (const anchor of dateAnchors) {
              // Leo lên container cha chứa trọn 1 review (tránh leo lên cả trang)
              let card = anchor.parentElement;
              for (let depth = 0; depth < 4 && card; depth++) {
                const cardText = (card.innerText || "").trim();
                if (cardText.length >= 30 && cardText.length <= 1600) break;
                card = card.parentElement;
              }
              if (!card) continue;

              const rawLines = (card.innerText || "")
                .split("\n")
                .map((l) => l.trim())
                .filter(Boolean);

              const dateMatch = (anchor.innerText || "").match(dateRegex);
              const dateStr = dateMatch ? dateMatch[1] : "";

              // Lọc bỏ tên user ẩn (d***1), dòng ngày giờ, "Phân loại hàng:", "Phản Hồi Của Người Bán", "Hữu ích?"
              const commentLines = [];
              let stopAtSellerReply = false;
              for (const line of rawLines) {
                if (/phản hồi của người bán|seller.?s response/i.test(line)) {
                  stopAtSellerReply = true;
                  break;
                }
                if (
                  dateRegex.test(line) ||
                  /^phân loại hàng/i.test(line) ||
                  /^hữu ích\??$/i.test(line) ||
                  /^báo cáo$/i.test(line) ||
                  /^\d+$/.test(line) ||
                  line.length <= 3 ||
                  /^[a-z0-9_.*]{2,15}$/i.test(line) && line.includes("*")
                ) {
                  continue;
                }
                commentLines.push(line);
              }
              if (stopAtSellerReply && commentLines.length === 0) continue;

              const commentText = commentLines.join(" ").trim();
              if (commentText.length < 4) continue;

              // Ước lượng số sao từ SVG/icon màu cam/vàng hoặc mặc định 5
              const svgs = Array.from(card.querySelectorAll("svg"));
              let stars = 0;
              for (const s of svgs) {
                const cls = String(s.getAttribute("class") || "");
                if (/rating-solid|star-fill|active/i.test(cls)) stars++;
              }
              if (stars < 1 || stars > 5) stars = 5;

              pushReview(stars, commentText, dateStr);
            }
          }

          return {
            product_name: title.slice(0, 140) || "Sản phẩm sàn TMĐT",
            product_url: url,
            is_mall: isMall,
            reviews
          };
        }
      });

      if (!scraped || !scraped.reviews || scraped.reviews.length === 0) {
        statusEl.textContent = "⚠️ Sản phẩm này chưa có bình luận chữ nào (chỉ có sao trống hoặc đang bị ẩn).\nHãy thử cuộn xuống phần Đánh giá có bình luận rồi bấm lại!";
        btn.disabled = false;
        return;
      }

      statusEl.textContent = `⏳ Đã hút ${scraped.reviews.length} review thật! Đang gửi về Server chấm điểm...`;
      const resp = await fetch(`${serverUrl}/api/review-ingest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(scraped)
      });
      const data = await resp.json();
      if (!data.success) throw new Error(data.error || "Server trả lỗi.");

      const r = data.result;
      statusEl.textContent =
        `✅ THÀNH CÔNG! (${scraped.reviews.length} review thật)\n` +
        `• Điểm Tin Cậy: ${r.trust_score}/100 (${r.tier_label})\n` +
        `• Chê thật: ${r.stats.real_defect_count} | Cờ 5★ ảo: ${r.stats.flagged_5star_count}\n` +
        `👉 Mở ${serverUrl} -> Tab Soi Review để xem chi tiết!`;
    } catch (err) {
      statusEl.textContent = "❌ Lỗi: " + (err.message || err);
    } finally {
      btn.disabled = false;
    }
  });
});
