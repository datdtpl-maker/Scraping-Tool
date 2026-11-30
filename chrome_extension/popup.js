document.addEventListener("DOMContentLoaded", () => {
  const serverInput = document.getElementById("serverUrl");
  const maxPagesSelect = document.getElementById("maxPages");
  const btn = document.getElementById("btnScan");
  const statusEl = document.getElementById("status");

  chrome.storage.local.get(["serverUrl", "maxPages"], (res) => {
    if (res.serverUrl) serverInput.value = res.serverUrl;
    if (res.maxPages) maxPagesSelect.value = String(res.maxPages);
  });

  btn.addEventListener("click", async () => {
    const serverUrl = (serverInput.value || "http://192.168.1.67:8080").replace(/\/+$/, "");
    const maxPages = parseInt(maxPagesSelect.value || "6", 10);
    chrome.storage.local.set({ serverUrl, maxPages });

    btn.disabled = true;
    statusEl.textContent = `⏳ Đang tự động bấm lọc 1★, 2★, 3★, 5★ & lật tối đa ${maxPages} trang/mức...\n(Vui lòng giữ nguyên tab Shopee trong ~10–20 giây)`;

    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.id) throw new Error("Không tìm thấy tab đang mở.");

      const [{ result: scraped }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        args: [maxPages],
        func: async (maxPagesPerTier) => {
          const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
          const url = location.href;
          const title = (document.querySelector("h1")?.innerText || document.title.split("|")[0] || "").trim();
          const isMall = /shopee mall|chính hãng|mall/i.test((document.body.innerText || "").slice(0, 2000));

          const reviews = [];
          const seen = new Set();

          const pushReview = (rating, text, dateStr = "") => {
            const clean = String(text || "").replace(/\s+/g, " ").trim();
            if (clean.length < 4) return false;
            const key = `${rating}|${clean.toLowerCase()}`;
            if (seen.has(key)) return false;
            seen.add(key);
            reviews.push({
              rating: Math.min(5, Math.max(1, Number(rating) || 5)),
              text: clean.slice(0, 600),
              date: dateStr || ""
            });
            return true;
          };

          // Hàm đọc toàn bộ review đang hiển thị trên trang hiện tại (miễn nhiễm đổi CSS class)
          const scrapeVisibleDomReviews = (forcedRating = null) => {
            const dateRegex = /(\d{4}-\d{2}-\d{2})(?:\s+\d{2}:\d{2})?/;
            const allNodes = Array.from(document.querySelectorAll("div, section, article, li"));
            const dateAnchors = allNodes.filter((el) => {
              if (el.children.length > 3) return false;
              const txt = (el.innerText || "").trim();
              return txt.length >= 10 && txt.length <= 150 && dateRegex.test(txt);
            });

            let added = 0;
            for (const anchor of dateAnchors) {
              // Bỏ qua phần "Similar Product Ratings" (sản phẩm tương tự ở dưới cùng)
              let pCheck = anchor;
              let inSimilar = false;
              for (let k = 0; k < 8 && pCheck; k++) {
                if (/similar product ratings|đánh giá sản phẩm tương tự/i.test((pCheck.previousElementSibling?.innerText || ""))) {
                  inSimilar = true;
                  break;
                }
                pCheck = pCheck.parentElement;
              }
              if (inSimilar) continue;

              let card = anchor.parentElement;
              for (let depth = 0; depth < 4 && card; depth++) {
                const cardText = (card.innerText || "").trim();
                if (cardText.length >= 30 && cardText.length <= 1800) break;
                card = card.parentElement;
              }
              if (!card) continue;

              const rawLines = (card.innerText || "")
                .split("\n")
                .map((l) => l.trim())
                .filter(Boolean);

              const dateMatch = (anchor.innerText || "").match(dateRegex);
              const dateStr = dateMatch ? dateMatch[1] : "";

              const commentLines = [];
              for (const line of rawLines) {
                if (/phản hồi của người bán|seller.?s response/i.test(line)) break;
                if (
                  dateRegex.test(line) ||
                  /^phân loại hàng/i.test(line) ||
                  /^hữu ích\??$/i.test(line) ||
                  /^báo cáo$/i.test(line) ||
                  /^\d+(?::\d{2})?$/.test(line) ||
                  line.length <= 3 ||
                  (!line.includes(" ") && /^[a-z0-9_.*\-]{3,30}$/i.test(line))
                ) {
                  continue;
                }
                commentLines.push(line);
              }

              const commentText = commentLines.join(" ").trim();
              if (commentText.length < 4) continue;

              let stars = forcedRating;
              if (!stars) {
                const svgs = Array.from(card.querySelectorAll("svg"));
                let cnt = 0;
                for (const s of svgs) {
                  const cls = String(s.getAttribute("class") || "");
                  if (/rating-solid|star-fill|active/i.test(cls)) cnt++;
                }
                stars = cnt >= 1 && cnt <= 5 ? cnt : 5;
              }

              if (pushReview(stars, commentText, dateStr)) added++;
            }
            return added;
          };

          // Tìm nút lọc sao trên Shopee (vd: "1 Sao (3)", "2 Sao (0)", "3 Sao (2)", "5 Sao (1k)")
          const findStarFilterBtn = (starNum) => {
            const candidates = Array.from(document.querySelectorAll("div, button, span"));
            const rx = new RegExp(`^${starNum}\\s*sao\\s*\\(\\s*([^)]+)\\s*\\)$`, "i");
            for (const el of candidates) {
              if (el.children.length > 1) continue;
              const txt = (el.innerText || "").trim();
              const m = txt.match(rx);
              if (m) {
                const countRaw = m[1].trim();
                const hasItems = countRaw !== "0";
                return { el, hasItems, countRaw };
              }
            }
            return null;
          };

          // Tìm nút Next ">" trong thanh phân trang đánh giá
          const findNextPageBtn = () => {
            // Ưu tiên class nút phải của Shopee
            const direct = document.querySelector("button.shopee-icon-button--right, button[aria-label*='Next'], button[aria-label*='Tiếp']");
            if (direct && !direct.disabled) return direct;

            // Fallback: tìm nút ">" nằm ngay sau số trang hiện tại
            const btns = Array.from(document.querySelectorAll("button"));
            for (let i = btns.length - 1; i >= 0; i--) {
              const b = btns[i];
              if (b.disabled) continue;
              const parentTxt = (b.parentElement?.innerText || "").replace(/\s+/g, " ");
              if (/\b1\b.*\b2\b/.test(parentTxt) && b === b.parentElement.lastElementChild) {
                return b;
              }
            }
            return null;
          };

          // Chạy lật trang tự động theo ĐẦY ĐỦ cả 5 mức sao (1★ -> 2★ -> 3★ -> 4★ -> 5★)
          const tiers = [1, 2, 3, 4, 5];
          let usedTierFilter = false;

          for (const star of tiers) {
            const filterBtn = findStarFilterBtn(star);
            if (!filterBtn) continue;
            usedTierFilter = true;
            if (!filterBtn.hasItems) continue; // Bỏ qua mức sao có (0) đánh giá

            filterBtn.el.scrollIntoView({ block: "center" });
            filterBtn.el.click();
            await sleep(950);

            let emptyPageStreak = 0;
            for (let page = 1; page <= maxPagesPerTier; page++) {
              const addedHere = scrapeVisibleDomReviews(star);
              if (addedHere === 0) {
                emptyPageStreak++;
              } else {
                emptyPageStreak = 0;
              }
              // Chỉ dừng sớm khi 3 trang liên tiếp đều không có thêm bình luận mới (tránh bỏ sót trang kế tiếp)
              if (page >= maxPagesPerTier || emptyPageStreak >= 3) break;

              const nextBtn = findNextPageBtn();
              if (!nextBtn) break;

              nextBtn.scrollIntoView({ block: "center" });
              nextBtn.click();
              await sleep(900);
            }
          }

          // Nếu không phải Shopee (vd: TikTok Shop) hoặc không thấy nút lọc sao -> quét DOM trực tiếp
          if (!usedTierFilter || reviews.length === 0) {
            scrapeVisibleDomReviews(null);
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
        statusEl.textContent = "⚠️ Chưa thấy bình luận chữ nào.\nHãy cuộn xuống đúng khung Đánh Giá Sản Phẩm rồi bấm lại!";
        btn.disabled = false;
        return;
      }

      statusEl.textContent = `⏳ Đã hút tổng cộng ${scraped.reviews.length} review thật đa trang (1★–5★)! Đang gửi về Server...`;
      const resp = await fetch(`${serverUrl}/api/review-ingest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(scraped)
      });
      const data = await resp.json();
      if (!data.success) throw new Error(data.error || "Server trả lỗi.");

      const r = data.result;
      statusEl.textContent =
        `✅ THÀNH CÔNG! (${scraped.reviews.length} review đa trang)\n` +
        `• Điểm Tin Cậy: ${r.trust_score}/100 (${r.tier_label})\n` +
        `• Chê thật: ${r.stats.real_defect_count} | Cờ 5★ ảo: ${r.stats.flagged_5star_count}\n` +
        `👉 Mở ${serverUrl} -> Tab Soi Review để xem 3 cột Khen/Chê!`;
    } catch (err) {
      statusEl.textContent = "❌ Lỗi: " + (err.message || err);
    } finally {
      btn.disabled = false;
    }
  });
});
