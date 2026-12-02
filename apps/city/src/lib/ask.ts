// ADR-124: an in-page confirm. Never window.confirm(): embedded and automated browsers
// suppress it (it returns false at once), which made a click look like it did nothing.
export function ask(title: string, body: string, ok = "Confirm"): Promise<boolean> {
  let d = document.getElementById("ask44") as HTMLDialogElement | null;
  if (!d) {
    d = document.createElement("dialog");
    d.id = "ask44";
    d.setAttribute("aria-modal", "true");
    document.body.appendChild(d);
  }
  d.replaceChildren();
  const h = document.createElement("h3"); h.textContent = title;
  const p = document.createElement("p"); p.className = "ask-body"; p.textContent = body;
  const row = document.createElement("div"); row.className = "ask-row";
  const no = document.createElement("button"); no.type = "button"; no.className = "cancel"; no.textContent = "Cancel";
  const yes = document.createElement("button"); yes.type = "button"; yes.className = "ok"; yes.textContent = ok;
  row.append(no, yes); d.append(h, p, row);
  const dlg = d;
  return new Promise((resolve) => {
    const done = (v: boolean) => { dlg.close(); resolve(v); };
    no.addEventListener("click", () => done(false));
    yes.addEventListener("click", () => done(true));
    dlg.addEventListener("cancel", () => resolve(false), { once: true });
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    yes.focus();
  });
}
