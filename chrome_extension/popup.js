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
    statusEl.textContent = "⏳ Đang đọc 100% review thật trên trang hiện tại...";

    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.id) throw new Error("Không tìm thấy tab đang mở.");

      const [{ result: scraped }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: () => {
          const url = location.href;
          const title = (document.querySelector("h1")?.innerText || document.title.split("|")[0] || "").trim();
          const isMall = /mall/i.test(document.body.innerText.slice(0, 1500));

          // Gom các khối review thật trên Shopee & TikTok Shop
          const selectors = [
            ".shopee-product-rating__main",
            "[data-testid='product-review-item']",
            "[class*='review-item']",
            "[class*='ReviewItem']",
            "[data-e2e*='review']"
          ];
          let nodes = [];
          for (const sel of selectors) {
            const found = Array.from(document.querySelectorAll(sel));
            if (found.length > 0) {
              nodes = found;
              break;
            }
          }

          const reviews = [];
          const seen = new Set();
          for (const node of nodes) {
            // Đếm số sao đặc (solid) của review đó
            let stars = node.querySelectorAll("svg.icon-rating-solid, svg[class*='star-fill'], [class*='star-active']").length;
            if (!stars || stars > 5) stars = 5;

            // Tách ngày nếu có
            const rawText = (node.innerText || "").replace(/\s+/g, " ").trim();
            const dateMatch = rawText.match(/(\d{4}-\d{2}-\d{2}|\d{1,2}\/\d{1,2}\/\d{2,4})/);
            const dateStr = dateMatch ? dateMatch[1] : "";

            // Lấy nội dung nhận xét sạch (ưu tiên thẻ comment con trên Shopee)
            const commentNode =
              node.querySelector(".shopee-product-rating__content") ||
              node.querySelector("[class*='comment']") ||
              node.querySelector("[class*='content']");
            const commentText = ((commentNode ? commentNode.innerText : rawText) || "").replace(/\s+/g, " ").trim();

            if (commentText.length >= 6 && !seen.has(commentText)) {
              seen.add(commentText);
              reviews.push({ rating: Math.min(5, Math.max(1, stars)), text: commentText.slice(0, 500), date: dateStr });
            }
          }

          return { product_name: title.slice(0, 140), product_url: url, is_mall: isMall, reviews };
        }
      });

      if (!scraped || !scraped.reviews || scraped.reviews.length === 0) {
        statusEl.textContent = "⚠️ Chưa thấy review nào trên màn hình.\nHãy cuộn xuống phần Đánh giá của sản phẩm Shopee/TikTok rồi bấm lại!";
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
