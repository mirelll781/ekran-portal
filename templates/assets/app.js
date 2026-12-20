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
