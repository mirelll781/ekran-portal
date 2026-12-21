// Ekran: stranica /statistika/ (podaci stižu s /api/prijava uz lozinku)
(function () {
  const f = document.getElementById("stf"), msg = document.getElementById("stm"), out = document.getElementById("sto");
  if (!f) return;
  let titles = {};
  fetch("/pretraga.json").then(r => r.json()).then(list => { list.forEach(x => { titles[x.u] = x.t; }); }).catch(() => {});
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const num = n => Number(n).toLocaleString("bs-BA");
  const MON = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
  const day = s => { const p = s.split("-"); return +p[2] + ". " + MON[+p[1] - 1]; };
  const name = p => p === "/" ? "Naslovna" : (titles[p] || p);

  function render(d) {
    const byDay = {}; d.dani.forEach(([k, n]) => { byDay[k] = n; });
    const days = [];
    const start = new Date(d.od + "T12:00:00");
    for (let i = 0; i < d.dana; i++) {
      const t = new Date(start.getTime() + i * 86400000);
      const k = t.getFullYear() + "-" + String(t.getMonth() + 1).padStart(2, "0") + "-" + String(t.getDate()).padStart(2, "0");
      days.push([k, byDay[k] || 0]);
    }
    const max = Math.max(1, ...days.map(x => x[1]));
    const avg = d.ukupno / Math.max(1, d.dana);
    let h = '<div class="stk">' +
      `<div><small>Danas</small><strong>${num(d.danas)}</strong></div>` +
      `<div><small>U periodu</small><strong>${num(d.ukupno)}</strong></div>` +
      `<div><small>Prosjek po danu</small><strong>${num(Math.round(avg))}</strong></div>` +
      `<div><small>Prijave na newsletter</small><strong>${num(d.prijave)}</strong></div></div>`;
    if (d.dana > 1) {
      h += '<h2>Pregledi po danima</h2><div class="sbars" role="img" aria-label="Pregledi po danima">' +
        days.map(([k, n]) => `<div class="sb" title="${day(k)}: ${num(n)}"><i style="height:${Math.round(n / max * 100)}%"></i></div>`).join("") +
        `</div><div class="sax sm"><span>${day(days[0][0])}</span><span>${day(days[days.length - 1][0])}</span></div>`;
      h += '<details><summary>Tabela po danima</summary><table class="stt"><tbody>' +
        days.slice().reverse().map(([k, n]) => `<tr><td>${day(k)}</td><td>${num(n)}</td></tr>`).join("") + "</tbody></table></details>";
    }
    h += '<h2>Najčitanije stranice</h2>' + (d.top.length ? '<table class="stt"><tbody>' +
      d.top.map(([p, n]) => `<tr><td><a href="${esc(p)}">${esc(name(p))}</a></td><td>${num(n)}</td></tr>`).join("") + "</tbody></table>" : "<p>Još nema pregleda u ovom periodu.</p>");
    h += `<p class="sm">Ukupno od početka brojanja: ${num(d.svega)} pregleda.</p>`;
    out.innerHTML = h;
  }

  async function load() {
    msg.textContent = "Učitavam...";
    try {
      const r = await fetch("/api/prijava", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({statistika: 1, lozinka: document.getElementById("stp").value, dana: +document.getElementById("std").value})});
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { msg.textContent = d.greska || "Greška (" + r.status + ")."; out.innerHTML = ""; return; }
      msg.textContent = "";
      render(d);
    } catch (e) { msg.textContent = "Server nije dostupan."; }
  }
  f.addEventListener("submit", ev => { ev.preventDefault(); load(); });
  document.getElementById("std").addEventListener("change", () => { if (document.getElementById("stp").value) load(); });
})();
