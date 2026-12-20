// Pretraga: učitava pretraga.json i filtrira u pregledniku (radi i bez kvačica: c = č/ć, s = š, z = ž, dj = đ)
(function () {
  const inp = document.getElementById("q"), out = document.getElementById("sres"), cnt = document.getElementById("scount");
  if (!inp) return;
  const norm = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "dj");
  const esc = s => s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  let data = [];
  function run() {
    const q = norm(inp.value.trim()), words = q.split(/\s+/).filter(Boolean);
    if (!words.length) { out.innerHTML = ""; cnt.textContent = data.length ? `Upišite pojam. U arhivi je ${data.length} tekstova.` : ""; return; }
    const res = data.map(a => {
      const t = norm(a.t), all = norm(a.t + " " + a.k + " " + a.c + " " + a.x);
      if (!words.every(w => all.includes(w))) return null;
      return [a, words.reduce((s, w) => s + (t.includes(w) ? 3 : 0) + (norm(a.k).includes(w) ? 1 : 0), 0)];
    }).filter(Boolean).sort((x, y) => y[1] - x[1]);
    cnt.textContent = res.length ? `Pronađeno: ${res.length}` : "Nema rezultata. Probajte drugi pojam.";
    out.innerHTML = res.map(([a]) => `<a class="sitem" href="${a.u}"><small>${esc(a.c)} · ${esc(a.d)}</small><strong>${esc(a.t)}</strong><span>${esc(a.k)}</span></a>`).join("");
  }
  inp.value = new URLSearchParams(location.search).get("q") || "";
  inp.addEventListener("input", () => { run(); history.replaceState(null, "", inp.value ? "?q=" + encodeURIComponent(inp.value) : location.pathname); });
  fetch("/pretraga.json").then(r => r.json()).then(d => { data = d; run(); }).catch(() => { cnt.textContent = "Pretraga trenutno nije dostupna."; });
})();
