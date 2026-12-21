// Ekran: prijava na newsletter i kopiranje linka
document.querySelectorAll(".nlf").forEach(f => f.addEventListener("submit", async ev => {
  ev.preventDefault();
  const msg = f.querySelector(".msg"), btn = f.querySelector("button");
  const body = {email: f.email.value.trim(), saglasnost: f.saglasnost.checked, web: f.web.value};
  btn.disabled = true; msg.textContent = "Šaljem…";
  try {
    const r = await fetch("/api/prijava", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    msg.textContent = r.ok ? "Hvala! Prijavljeni ste na jutarnji pregled." : (d.greska || "Prijava nije uspjela. Pokušajte ponovo.");
    if (r.ok) f.reset();
  } catch (e) { msg.textContent = "Nema veze sa serverom. Pokušajte ponovo za minut."; }
  btn.disabled = false;
}));
document.querySelectorAll(".copy").forEach(b => b.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(b.dataset.url); b.textContent = "Link kopiran"; }
  catch (e) { b.textContent = b.dataset.url; }
}));

// Karusel glavnih vijesti: tačkice, strelice, automatska smjena svakih 7 sekundi
document.querySelectorAll(".hero").forEach(h => {
  const track = h.querySelector(".track"), slides = [...h.querySelectorAll(".slide")], dots = [...h.querySelectorAll(".dot")];
  if (slides.length < 2) return;
  let i = 0, timer = null;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const mark = n => dots.forEach((d, k) => d.setAttribute("aria-current", k === n));
  const go = n => { i = (n + slides.length) % slides.length; track.scrollTo({left: slides[i].offsetLeft, behavior: reduce ? "auto" : "smooth"}); mark(i); };
  const start = () => { if (!reduce) { clearInterval(timer); timer = setInterval(() => go(i + 1), 7000); } };
  const stop = () => clearInterval(timer);
  dots.forEach((d, k) => d.addEventListener("click", () => { go(k); start(); }));
  track.addEventListener("scroll", () => { const n = Math.round(track.scrollLeft / track.clientWidth); if (n !== i) { i = n; mark(i); } }, {passive: true});
  h.addEventListener("mouseenter", stop); h.addEventListener("mouseleave", start);
  h.addEventListener("focusin", stop); h.addEventListener("focusout", start);
  h.tabIndex = 0;
  h.addEventListener("keydown", ev => { if (ev.key === "ArrowRight") { go(i + 1); start(); } if (ev.key === "ArrowLeft") { go(i - 1); start(); } });
  mark(0); start();
});

// Brojač čitanosti: samo putanja, bez kolačića i bez ID-a posjetioca
(function () {
  try {
    if (navigator.webdriver || location.hostname === "localhost") return;
    const p = location.pathname, k = "ekran-v:" + p;
    if (p.indexOf("/statistika") === 0 || p.indexOf("/odjava") === 0) return;
    try { if (sessionStorage.getItem(k)) return; sessionStorage.setItem(k, "1"); } catch (e) {}
    const body = JSON.stringify({pogled: p});
    if (!(navigator.sendBeacon && navigator.sendBeacon("/api/prijava", new Blob([body], {type: "application/json"}))))
      fetch("/api/prijava", {method: "POST", headers: {"Content-Type": "application/json"}, body, keepalive: true}).catch(() => {});
  } catch (e) {}
})();
