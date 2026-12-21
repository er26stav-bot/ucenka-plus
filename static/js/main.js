function openBuyModal(productId, productName) {
  const m = document.getElementById("buy-modal");
  if (!m) return;
  document.getElementById("buy-product-id").value = productId;
  document.getElementById("buy-product-name").textContent = productName || "";
  document.getElementById("buy-result").textContent = "";
  document.getElementById("buy-form").reset();
  m.classList.add("open");
}
function closeBuyModal() { document.getElementById("buy-modal").classList.remove("open"); }
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("buy-form");
  if (form) form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const res = await fetch("/api/lead", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ product_id: parseInt(fd.get("product_id")) || null, name: fd.get("name"), phone: fd.get("phone"), comment: fd.get("comment") })
    });
    const data = await res.json();
    const result = document.getElementById("buy-result");
    if (data.ok) { result.textContent = "✅ Спасибо! Менеджер свяжется с вами."; result.className = "form-result ok"; setTimeout(closeBuyModal, 2500); }
    else { result.textContent = "❌ " + (data.error || "Ошибка"); result.className = "form-result err"; }
  });
});


// Защита от битых ссылок и hotlink-блокировок
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("img").forEach((img) => {
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", () => {
      img.style.display = "none";
      const parent = img.parentElement;
      if (parent && !parent.querySelector(".no-image")) {
        const div = document.createElement("div");
        div.className = "no-image" + (parent.classList.contains("product-gallery") ? " large" : "");
        div.textContent = "Фото по запросу";
        parent.appendChild(div);
      }
    });
  });
});

// --- Увеличение фото (Lightbox) ---
function openLightbox(src) {
  if (!src) return;
  const lb = document.getElementById('lightbox');
  const img = document.getElementById('lightbox-img');
  if (!lb || !img) return;
  img.src = src;
  lb.classList.add('open');
  document.body.style.overflow = 'hidden';
}

function closeLightbox() {
  const lb = document.getElementById('lightbox');
  if (!lb) return;
  lb.classList.remove('open');
  document.body.style.overflow = '';
}

document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape') closeLightbox();
});
