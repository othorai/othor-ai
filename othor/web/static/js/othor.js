/* SPDX-License-Identifier: Apache-2.0 */
// Small behaviours only: code boxes move focus and paste across; Copy copies the question.

// 0.29 · A table marked data-sort-table sorts by a click (or Enter) on a column with data-sort
// ("num" or "text"); each cell's data-v is its raw value. The server's order comes first; a
// second click reverses; aria-sort says which way. The footer row ("Others") stays last.
function sortTable(th) {
  const table = th.closest("table[data-sort-table]");
  if (!table || !table.tBodies[0]) return;
  const ths = [...th.parentElement.children];
  const i = ths.indexOf(th);
  const down = th.getAttribute("aria-sort") !== "descending";
  ths.forEach((x) => x.removeAttribute("aria-sort"));
  th.setAttribute("aria-sort", down ? "descending" : "ascending");
  const num = th.dataset.sort === "num";
  const val = (tr) => { const c = tr.children[i]; const v = c ? (c.dataset.v ?? c.textContent) : ""; return num ? parseFloat(v) || 0 : v.toLowerCase(); };
  const rows = [...table.tBodies[0].rows];
  rows.sort((a, b) => { const x = val(a), y = val(b); const d = num ? x - y : x.localeCompare(y); return down ? -d : d; });
  rows.forEach((r) => table.tBodies[0].appendChild(r));
}
document.addEventListener("click", (e) => {
  const th = e.target.closest("table[data-sort-table] th[data-sort]");
  if (th) sortTable(th);
});
document.addEventListener("keydown", (e) => {
  const th = e.target.closest && e.target.closest("table[data-sort-table] th[data-sort]");
  if (th && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); sortTable(th); }
});
// A company address is lowercase only (#115): lower-cased in place as it is typed, the caret kept.
document.addEventListener("input", (e) => {
  const f = e.target;
  if (!f.matches || !f.matches("input[data-lowercase]")) return;
  const low = f.value.toLowerCase();
  if (low === f.value) return;
  const at = f.selectionStart;
  f.value = low;
  if (at !== null) f.setSelectionRange(at, at);
});
document.addEventListener("input", (e) => {
  const box = e.target.closest("[data-code-boxes] .digit");
  if (box && box.value && box.nextElementSibling) box.nextElementSibling.focus();
});
document.addEventListener("paste", (e) => {
  const box = e.target.closest("[data-code-boxes] .digit");
  if (!box) return;
  const digits = (e.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, 6);
  if (!digits) return;
  e.preventDefault();
  const boxes = box.parentElement.querySelectorAll(".digit");
  digits.split("").forEach((d, i) => { if (boxes[i]) boxes[i].value = d; });
  (boxes[Math.min(digits.length, 5)] || box).focus();
});
document.addEventListener("keydown", (e) => {
  const box = e.target.closest("[data-code-boxes] .digit");
  if (!box) return;
  const group = box.parentElement;
  const all = [...group.querySelectorAll(".digit")];
  const digit = /^\d$/.test(e.key);
  // #41: after a wrong code the first key starts over: the old digits go, the typed one fills the
  // first box (never a mix of old and new digits, which the six-digit auto-submit would send)
  if (group.classList.contains("is-error") && (digit || e.key === "Backspace")) {
    e.preventDefault();
    group.classList.remove("is-error");
    all.forEach((b) => { b.value = ""; });
    if (digit) { all[0].value = e.key; (all[1] || all[0]).focus(); } else all[0].focus();
    return;
  }
  if (digit && box.value) { // typing into a filled box replaces its digit
    e.preventDefault();
    box.value = e.key;
    box.dispatchEvent(new Event("input", { bubbles: true }));
    return;
  }
  if (e.key === "Backspace" && !box.value && box.previousElementSibling) { // one press a digit
    e.preventDefault();
    box.previousElementSibling.value = "";
    box.previousElementSibling.focus();
  }
});
// Every Copy button (one script): data-copy-text="…", data-copy="…" (or empty: the question
// beside it), data-copy-target="#id" (an element's text). The clipboard API, then a "Copied"
// toast; where the browser doesn't allow it, the text is selected for Ctrl+C / ⌘C.
function copyToast(text, ms = 2500) {
  let dock = document.getElementById("toast-dock");
  if (!dock) {
    dock = document.createElement("div");
    dock.id = "toast-dock";
    dock.className = "toast-dock";
    dock.setAttribute("aria-live", "polite");
    document.body.appendChild(dock);
  }
  const t = document.createElement("div");
  t.className = "toast";
  t.setAttribute("role", "status");
  const dot = document.createElement("span");
  dot.className = "dot accent";
  const msg = document.createElement("span");
  msg.textContent = text;
  t.append(dot, msg);
  dock.replaceChildren(t);
  setTimeout(() => { if (t.isConnected) t.remove(); }, ms);
}
function selectText(el) {
  if (!el) return false;
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) { el.focus(); el.select(); return true; }
  const range = document.createRange();
  range.selectNodeContents(el);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
  return true;
}
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-copy], [data-copy-text], [data-copy-target]");
  if (!btn) return;
  let text = btn.dataset.copyText || btn.dataset.copy || "";
  let el = btn.dataset.copyTarget ? document.querySelector(btn.dataset.copyTarget) : null;
  if (!el && !text) el = btn.closest(".ask")?.querySelector(".q");
  if (el && !text) text = el.innerText.trim();
  if (!text) return;
  const fallback = () => {
    const mac = /mac|iphone|ipad/i.test(navigator.userAgentData?.platform || navigator.platform || navigator.userAgent);
    if (selectText(el)) copyToast(`Selected · press ${mac ? "⌘C" : "Ctrl+C"} to copy`);
    else copyToast("Copy isn’t allowed here · select the text and copy it");
  };
  if (navigator.clipboard && window.isSecureContext !== false) {
    navigator.clipboard.writeText(text).then(() => copyToast("Copied"), fallback);
  } else {
    fallback();
  }
});
// "Resend code (0:42)": count down, then enable the resend button.
function tickCountdowns() {
  document.querySelectorAll("[data-countdown]").forEach((el) => {
    let s = parseInt(el.dataset.countdown, 10);
    if (isNaN(s) || s <= 0) return;
    s -= 1;
    el.dataset.countdown = String(s);
    el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    if (s === 0) {
      const btn = el.closest("[data-resend]");
      if (btn) { btn.disabled = false; if (btn.classList.contains("link-muted")) btn.textContent = "Resend code"; }
    }
  });
}
setInterval(tickCountdowns, 1000);
// Six digits entered: submit the code form (the button stays for keyboards and screen readers).
// Not where the click is the decision (Delete company: data-no-autosubmit).
document.addEventListener("input", (e) => {
  const boxes = e.target.closest("[data-code-boxes]");
  if (!boxes || boxes.hasAttribute("data-no-autosubmit")) return;
  const all = [...boxes.querySelectorAll(".digit")];
  if (all.every((b) => /^\d$/.test(b.value))) boxes.closest("form")?.requestSubmit();
});
// A code form goes once (#117): a paste or autofill fills every box (one input event each) and
// Continue or Enter can follow; the second post found the sign-in done and showed the email step.
document.addEventListener("submit", (e) => {
  const form = e.target;
  if (!form.querySelector || !form.querySelector("[data-code-boxes]")) return;
  if (form.dataset.sent) { e.preventDefault(); return; }
  form.dataset.sent = "1";
}, true);
// Back to a page from the browser's cache: its code form can be sent again.
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-sent]").forEach((f) => delete f.dataset.sent);
});
// 2kb: ticking an Ignored row shows the select bar with the count.
document.addEventListener("change", (e) => {
  if (!e.target.matches("[data-select-row]")) return;
  const form = e.target.closest("form");
  const n = form.querySelectorAll("[data-select-row]:checked").length;
  const bar = form.querySelector("[data-select-bar]");
  if (!bar) return;
  bar.hidden = n === 0;
  bar.querySelector("[data-selected-count]").textContent = `${n} selected`;
});
// 2kb · Clear (a reset button) unticks every row and hides the bar.
document.addEventListener("reset", (e) => {
  const bar = e.target.querySelector && e.target.querySelector("[data-select-bar]");
  if (bar) setTimeout(() => { bar.hidden = true; }, 0);
});
// Menus are Alpine components (M12, below); without JavaScript they are plain <details>.
// A select that applies on change (10c last row).
document.addEventListener("change", (e) => {
  if (e.target.matches("select[data-autosubmit]")) e.target.form?.requestSubmit();
});
// 2d: Copy the draft into the message; a "Seen in your files" chip adds itself to the input.
document.addEventListener("click", (e) => {
  const copy = e.target.closest("[data-copy-to]");
  if (copy) {
    const from = document.querySelector(copy.dataset.copyFrom);
    const to = document.querySelector(copy.dataset.copyTo);
    if (from && to) { to.value = from.innerText.trim(); to.focus(); }
    return;
  }
  const chip = e.target.closest("[data-append-to]");
  if (!chip) return;
  const input = document.querySelector(chip.dataset.appendTo);
  if (!input) return;
  const parts = input.value.split(",").map((x) => x.trim()).filter(Boolean);
  if (!parts.includes(chip.dataset.value)) parts.push(chip.dataset.value);
  input.value = parts.join(", ");
  chip.remove();
});
// 0.61.17: a file too large is said before anything is sent (data-max-mb: each file; data-max-all:
// together). The server refuses it too; this saves the wait. First, so the form isn't submitted.
document.addEventListener("change", (e) => {
  const input = e.target;
  if (!input.matches('input[type="file"][data-max-mb]') || !input.files) return;
  const files = [...input.files], each = +input.dataset.maxMb, all = +(input.dataset.maxAll || each);
  const big = files.find((f) => f.size > each * 1048576);
  if (!big && files.reduce((n, f) => n + f.size, 0) <= all * 1048576) return;
  e.stopImmediatePropagation();
  input.value = "";
  sayToast(big ? `“${big.name}” is too large. Files up to ${each} MB.`
    : `Too large to send at once. Add the files in smaller groups, up to ${all} MB together.`);
});
// 2b: choosing or dropping files submits the upload form.
document.addEventListener("change", (e) => {
  if (!e.target.matches("[data-autosubmit]")) return;
  const form = e.target.closest("form");
  const name = form && form.querySelector("[data-busy-name]");  // 0.42: the file being read
  if (name && e.target.files && e.target.files[0]) name.textContent = e.target.files[0].name;
  form?.requestSubmit();
});
// 0.42 · Update from a document: unticking a row updates the count in place ("Apply 11 changes",
// "1 unticked · 1 for the chat"); the server counts the same way when the list first shows.
document.addEventListener("change", (e) => {
  const box = e.target.closest("input[data-tick][form]");
  if (!box) return;
  const form = document.getElementById(box.getAttribute("form"));
  if (!form || !form.hasAttribute("data-tick-form")) return;
  const all = [...document.querySelectorAll(`input[data-tick][form="${CSS.escape(form.id)}"]`)];
  const n = all.filter((x) => x.checked).length;
  const label = form.querySelector("[data-tick-label]");
  if (label) {
    label.textContent = `Apply ${n.toLocaleString("en-IN")} change${n === 1 ? "" : "s"}`;
    label.disabled = n === 0;
  }
  const foot = document.querySelector("[data-tick-foot]");
  if (foot) {
    const off = all.length - n;
    const chats = Number(form.dataset.chats || 0);
    foot.textContent = [off ? `${off.toLocaleString("en-IN")} unticked` : "", chats ? `${chats.toLocaleString("en-IN")} for the chat` : ""].filter(Boolean).join(" · ");
  }
});
// chips input: Enter or comma adds a chip, × removes one; the hidden field keeps "a, b".
function syncChips(box) {
  const vals = [...box.querySelectorAll("[data-chip]")].map((c) => c.dataset.chip);
  box.querySelector("[data-chips-value]").value = vals.join(", ");
}
document.addEventListener("click", (e) => {
  const x = e.target.closest("[data-chip-remove]");
  if (!x) return;
  const box = x.closest("[data-chips]");
  x.closest("[data-chip]").remove();
  syncChips(box);
});
document.addEventListener("keydown", (e) => {
  const input = e.target.closest("[data-chip-add]");
  if (!input || (e.key !== "Enter" && e.key !== ",")) return;
  e.preventDefault();
  const v = input.value.trim().replace(/,$/, "");
  if (!v) return;
  const box = input.closest("[data-chips]");
  if (![...box.querySelectorAll("[data-chip]")].some((c) => c.dataset.chip === v)) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.dataset.chip = v;
    chip.textContent = v;
    const x = document.createElement("button");
    x.type = "button"; x.className = "chip-x"; x.textContent = "×";
    x.setAttribute("aria-label", "Remove " + v); x.dataset.chipRemove = "";
    chip.appendChild(x);
    box.insertBefore(chip, input);
  }
  input.value = "";
  syncChips(box);
});

// Errors (M11a): an HTMX request that fails gets 9a's error toast from the server
// (X-Othor-Toast); it goes into the toast dock, and Retry sends the same request again.
function toastDock() {
  let dock = document.getElementById("toast-dock");
  if (!dock) {
    dock = document.createElement("div");
    dock.id = "toast-dock";
    dock.className = "toast-dock";
    dock.setAttribute("aria-live", "polite");
    document.body.appendChild(dock);
  }
  return dock;
}
function sayToast(text) {
  const t = document.createElement("div");
  t.className = "toast err";
  t.setAttribute("role", "status");
  const dot = document.createElement("span");
  dot.className = "dot neg";
  const msg = document.createElement("span");
  msg.textContent = text;
  t.append(dot, msg);
  toastDock().replaceChildren(t);
}
document.addEventListener("htmx:beforeSwap", (e) => {
  const xhr = e.detail.xhr;
  if (!xhr || xhr.getResponseHeader("X-Othor-Toast") !== "1") return;
  e.detail.shouldSwap = true;
  e.detail.isError = false;
  e.detail.target = toastDock();
  e.detail.swapOverride = "innerHTML";
  const cfg = e.detail.requestConfig || {};
  toastDock()._retry = { verb: cfg.verb, path: cfg.path, elt: cfg.elt };
});
document.addEventListener("htmx:sendError", () => {
  const dock = toastDock();
  dock.innerHTML = "";
  const t = document.createElement("div");
  t.className = "toast err";
  t.setAttribute("role", "status");
  const dot = document.createElement("span");
  dot.className = "dot neg";
  const msg = document.createElement("span");
  msg.textContent = navigator.onLine ? "Couldn’t reach Othor AI" : "You’re offline.";
  t.append(dot, msg);
  dock.append(t);
});
document.addEventListener("click", (e) => {
  const btn = e.target.closest(".toast .retry");
  if (!btn) return;
  const dock = btn.closest("#toast-dock");
  const r = dock && dock._retry;
  btn.closest(".toast").remove();
  if (r && r.verb && r.path && window.htmx) htmx.ajax(r.verb.toUpperCase(), r.path, { source: r.elt });
  else location.reload();
});
// #364 (owner, 11 Dec 2026: in two demos, Why? and other Data Spy tabs sometimes stayed on their
// loading steps). A part that loads on its own once shown (data-lazy, hx-trigger "load,
// othor:retry") never waits for ever and is never left blank: a load that fails, drops or runs
// past its timeout is asked again once by itself; if that fails too, its steps (data-lazy-busy)
// step aside for one calm line (data-lazy-failed) whose Try again asks once more, in place.
(function () {
  const LAZY = "[data-lazy]";
  const busy = (el, on) => {
    el.querySelectorAll("[data-lazy-busy]").forEach((x) => { x.hidden = !on; });
    el.querySelectorAll("[data-lazy-failed]").forEach((x) => { x.hidden = on; });
    el.setAttribute("aria-busy", on ? "true" : "false");
  };
  const ask = (el) => { if (window.htmx && document.contains(el)) htmx.trigger(el, "othor:retry"); };
  function failed(e) {
    const el = e.detail && e.detail.elt;
    if (!el || !el.matches || !el.matches(LAZY) || !document.contains(el)) return;
    const status = e.detail.xhr ? e.detail.xhr.status : 0;
    const tries = Number(el.dataset.lazyTries || 0) + 1;
    el.dataset.lazyTries = String(tries);
    // a 4xx says the same thing twice (the finding has gone): the line at once
    if (tries < 2 && !(status >= 400 && status < 500)) { setTimeout(() => ask(el), 1200); return; }
    busy(el, false);
  }
  ["htmx:responseError", "htmx:sendError", "htmx:timeout"].forEach((ev) => document.addEventListener(ev, failed));
  document.addEventListener("click", (e) => {
    const btn = e.target.closest && e.target.closest("[data-lazy-retry]");
    const el = btn && btn.closest(LAZY);
    if (!el) return;
    e.preventDefault();
    el.dataset.lazyTries = "0";
    busy(el, true);
    ask(el);
  });
})();
// An error toast never stands in the way (bug #68): a click on it (not on Retry) or anywhere
// else closes it, and the next request clears it; the click itself still goes through.
document.addEventListener("click", (e) => {
  const dock = document.getElementById("toast-dock");
  if (!dock || !dock.querySelector(".toast.err")) return;
  if (e.target.closest(".toast .retry, .toast a")) return;
  dock.querySelectorAll(".toast.err").forEach((t) => t.remove());
}, true);
document.addEventListener("htmx:beforeRequest", () => {
  const dock = document.getElementById("toast-dock");
  if (dock) dock.querySelectorAll(".toast.err").forEach((t) => t.remove());
});
// A live "N of M" beside a group of tick boxes: <span data-checked-count="NAME" data-of="M">
// counts the form's ticked inputs named NAME (Look back's "What to run", #69).
document.addEventListener("change", (e) => {
  const el = e.target;
  if (!(el instanceof HTMLInputElement) || el.type !== "checkbox" || !el.form || !el.name) return;
  const name = CSS.escape(el.name);
  el.form.querySelectorAll(`[data-checked-count="${name}"]`).forEach((c) => {
    const n = el.form.querySelectorAll(`input[name="${name}"]:checked`).length;
    c.textContent = `${n} of ${c.dataset.of}`;
  });
});
// Offline (9a): the callout while the browser has no network.
function offline() {
  const slot = document.getElementById("offline-slot");
  if (slot) slot.hidden = navigator.onLine;
}
window.addEventListener("online", offline);
window.addEventListener("offline", offline);
document.addEventListener("DOMContentLoaded", offline);
// A Look back report being made (#79, #80): the othor_lb_wait cookie names it. Any other page asks
// every 10 s whether it's ready; when it is, the note (its headline and Open) goes in the toast
// dock and the server clears the cookie. The report's own page shows it there instead.
document.addEventListener("DOMContentLoaded", () => {
  const m = document.cookie.match(/(?:^|; )othor_lb_wait=([0-9a-f-]{36})/);
  if (!m || location.pathname === "/look-back/" + m[1]) return;
  const timer = setInterval(async () => {
    try {
      const r = await fetch("/look-back/" + m[1] + "/ready", { credentials: "same-origin" });
      if (r.status === 204) return;
      clearInterval(timer);
      const html = r.ok ? (await r.text()).trim() : "";
      if (html) toastDock().innerHTML = html;
    } catch (_) { /* offline: the offline line says so */ }
  }, 10000);
});

// Slides that turn by themselves (data-turns="<seconds>", the sample's wait, 22 Dec 2026): one
// child shown at a time (.on), the next every few seconds. They turn under reduced motion too:
// the CSS drops the slide-in there, and a still first slide taught nothing (owner, 23 Dec 2026,
// on a Mac with Reduce motion on).
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-turns]").forEach((box) => {
    const all = Array.from(box.children);
    if (all.length < 2) return;
    let i = 0;
    setInterval(() => {
      all[i].classList.remove("on");
      i = (i + 1) % all.length;
      all[i].classList.add("on");
    }, (Number(box.dataset.turns) || 7) * 1000);
  });
});

// Stale page (9a): a page drawn from a run (data-run="<number>") checks once a minute whether
// a newer run has finished, and offers Reload.
document.addEventListener("DOMContentLoaded", () => {
  if (!document.querySelector("[data-run]")) return;
  const timer = setInterval(async () => {
    // read each time: Run again now redraws the page in place with its new run (v0.11)
    const el = document.querySelector("[data-run]");
    const seen = el ? el.dataset.run : null;
    if (!seen) return;
    try {
      const r = await fetch("/runs/latest", { method: "HEAD", credentials: "same-origin" });
      const now = r.headers.get("X-Othor-Run");
      if (r.ok && now && now !== seen) {
        clearInterval(timer);
        const slot = document.createElement("div");
        slot.className = "stale-slot";
        const box = document.createElement("div");
        box.className = "stale";
        box.setAttribute("role", "status");
        box.append("A newer run finished. ");
        const a = document.createElement("a");
        a.className = "link-u";
        a.href = "";
        a.textContent = "Reload";
        box.append(a);
        slot.append(box);
        document.body.append(slot);
      }
    } catch (_) { /* offline: the offline line says so */ }
  }, 60000);
});

// ---------------------------------------------------------------------------------------------
// M12 · Alpine components (the CSP build: templates name a component, never an expression).
// Menus, popovers and tab bars. Every one works without JavaScript: a menu is a <details>, a
// popover's text is in the page, a tab is a link.
document.addEventListener("alpine:init", () => {
  const Alpine = window.Alpine;
  // listbox (M11c): our own open list over a native <select>. The select stays the form value;
  // on a coarse pointer (phones) the native picker is kept.
  Alpine.data("listbox", () => ({
    init() {
      const wrap = this.$el;
      const sel = wrap.querySelector("select");
      if (!sel || window.matchMedia("(pointer: coarse)").matches) return;
      wrap.classList.add("lb-on");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = sel.className + " lb-button";
      btn.setAttribute("aria-haspopup", "listbox");
      btn.setAttribute("aria-expanded", "false");
      const lab = sel.id && document.querySelector(`label[for="${sel.id}"]`);
      if (lab) { lab.id = lab.id || `${sel.id}-l`; btn.setAttribute("aria-labelledby", `${lab.id} ${sel.id}-b`); lab.htmlFor = `${sel.id}-b`; }
      btn.id = `${sel.id}-b`;
      if (!lab && sel.getAttribute("aria-label")) btn.setAttribute("aria-label", sel.getAttribute("aria-label"));
      const list = document.createElement("div");
      list.className = "lb-menu";
      list.setAttribute("role", "listbox");
      list.id = `${sel.id}-list`;
      list.hidden = true;
      btn.setAttribute("aria-controls", list.id);
      const opts = [];
      const add = (o) => {
        const d = document.createElement("div");
        d.className = "lb-opt";
        d.setAttribute("role", "option");
        d.id = `${sel.id}-o${opts.length}`;
        const t = document.createElement("span");
        t.className = "lb-t";
        t.textContent = o.textContent;
        d.append(t);
        if (o.dataset.sub) { const s2 = document.createElement("span"); s2.className = "lb-sub"; s2.textContent = o.dataset.sub; t.append(s2); }
        d.addEventListener("mousedown", (e) => e.preventDefault());
        d.addEventListener("click", () => pick(opts.indexOf(d)));
        d.addEventListener("mousemove", () => move(opts.indexOf(d)));
        d._o = o;
        opts.push(d);
        list.append(d);
      };
      for (const ch of sel.children) {
        if (ch.tagName === "OPTGROUP") {
          const g = document.createElement("p");
          g.className = "lb-grp";
          g.textContent = ch.label;
          list.append(g);
          [...ch.children].forEach(add);
        } else add(ch);
      }
      if (wrap.dataset.note) { const n = document.createElement("p"); n.className = "lb-note"; n.textContent = wrap.dataset.note; list.append(n); }
      sel.after(btn, list);
      let active = -1;
      const label = () => {
        const o = sel.selectedOptions[0];
        btn.textContent = o ? o.textContent : "";
        opts.forEach((d) => { const on = d._o.selected; d.classList.toggle("is-on", on); d.setAttribute("aria-selected", on ? "true" : "false"); });
      };
      const move = (i) => {
        if (i < 0 || i >= opts.length) return;
        if (opts[active]) opts[active].classList.remove("is-active");
        active = i;
        opts[i].classList.add("is-active");
        btn.setAttribute("aria-activedescendant", opts[i].id);
        // scroll the list only: scrollIntoView also scrolled the page sideways (#18)
        const o = opts[i];
        if (o.offsetTop < list.scrollTop) list.scrollTop = o.offsetTop - 4;
        else if (o.offsetTop + o.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = o.offsetTop + o.offsetHeight - list.clientHeight + 4;
      };
      // The list sits on the window, under the button (#18): a card's overflow can't clip it; it
      // lines up with the button's right edge when there's no room on the right, and opens upward
      // when there's more room above. A scroll or resize outside it moves it with its button.
      const place = () => {
        const r = btn.getBoundingClientRect(), gap = 4, edge = 8;
        const w = Math.max(r.width, 200);
        list.style.width = `${w}px`;
        list.style.left = `${r.left + w > innerWidth - edge ? Math.max(edge, r.right - w) : r.left}px`;
        const below = innerHeight - r.bottom - gap - edge, above = r.top - gap - edge;
        const up = below < Math.min(320, list.scrollHeight) && above > below;
        list.style.maxHeight = `${Math.min(320, up ? above : below)}px`;
        list.style.top = up ? "" : `${r.bottom + gap}px`;
        list.style.bottom = up ? `${innerHeight - r.top + gap}px` : "";
      };
      const away = (e) => { if (e.target !== list && !list.contains(e.target)) place(); };
      const open = () => {
        list.hidden = false;
        place();
        addEventListener("scroll", away, true);
        addEventListener("resize", away);
        btn.setAttribute("aria-expanded", "true");
        btn.classList.add("is-open");
        move(Math.max(0, opts.findIndex((d) => d._o.selected)));
      };
      const close = (focus) => {
        list.hidden = true;
        removeEventListener("scroll", away, true);
        removeEventListener("resize", away);
        btn.setAttribute("aria-expanded", "false");
        btn.classList.remove("is-open");
        btn.removeAttribute("aria-activedescendant");
        if (focus) btn.focus();
      };
      const pick = (i) => {
        if (!opts[i]) return;
        if (!opts[i]._o.selected) {
          sel.value = opts[i]._o.value;
          sel.dispatchEvent(new Event("change", { bubbles: true }));
        }
        label();
        close(true);
      };
      let typed = "", timer;
      btn.addEventListener("click", () => (list.hidden ? open() : close(false)));
      btn.addEventListener("keydown", (e) => {
        const k = e.key;
        if (list.hidden) {
          if (["ArrowDown", "ArrowUp", "Enter", " "].includes(k)) { e.preventDefault(); open(); }
          return;
        }
        if (k === "ArrowDown") { e.preventDefault(); move(Math.min(active + 1, opts.length - 1)); }
        else if (k === "ArrowUp") { e.preventDefault(); move(Math.max(active - 1, 0)); }
        else if (k === "Home") { e.preventDefault(); move(0); }
        else if (k === "End") { e.preventDefault(); move(opts.length - 1); }
        else if (k === "Enter" || k === " ") { e.preventDefault(); pick(active); }
        else if (k === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); }
        else if (k === "Tab") close(false);
        else if (k.length === 1) {
          typed += k.toLowerCase();
          clearTimeout(timer);
          timer = setTimeout(() => { typed = ""; }, 600);
          const i = opts.findIndex((d) => d._o.textContent.toLowerCase().startsWith(typed));
          if (i >= 0) move(i);
        }
      });
      btn.addEventListener("blur", () => close(false));
      sel.addEventListener("change", label);
      label();
    },
  }));

  const menuItems = (d) => [...d.querySelectorAll("[role=menuitem], .menu a, .menu button")]
    .filter((x) => !x.disabled && x.offsetParent !== null);

  // menu: on a <details>. One open at a time; Escape and an outside click close it; arrow keys
  // move through the items; focus goes back to the trigger.
  // A menu near the foot of a clipping box (a table card scrolls sideways, so it clips) or of
  // the window opens upward instead of being cut off (M12b, 2ka/2ke).
  const flip = (d) => {
    const pop = d.querySelector(":scope > :not(summary)");
    if (!pop) return;
    d.classList.remove("opens-up");
    const box = pop.getBoundingClientRect();
    let limit = window.innerHeight;
    for (let p = d.parentElement; p; p = p.parentElement) {
      const o = getComputedStyle(p);
      if (/(auto|scroll|hidden|clip)/.test(o.overflowY + o.overflowX)) { limit = Math.min(limit, p.getBoundingClientRect().bottom); break; }
    }
    const room = d.getBoundingClientRect().top;
    if (box.bottom > limit && room > box.height) d.classList.add("opens-up");
  };
  Alpine.data("menu", () => ({
    init() {
      const d = this.$el;
      const trigger = d.querySelector(":scope > summary");
      d.dataset.menu = "";
      trigger.setAttribute("aria-haspopup", "menu");
      const sync = () => trigger.setAttribute("aria-expanded", d.open ? "true" : "false");
      sync();
      d.addEventListener("toggle", () => {
        sync();
        if (d.open) document.querySelectorAll("details[data-menu][open]").forEach((o) => { if (o !== d) o.open = false; });
        if (d.open) flip(d);
      });
      d.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && d.open) {
          e.stopPropagation();
          d.open = false;
          trigger.focus();
        } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          if (!d.open) { d.open = true; sync(); }
          const items = menuItems(d);
          if (!items.length) return;
          const i = items.indexOf(document.activeElement);
          const next = e.key === "ArrowDown" ? (i + 1) % items.length : (i <= 0 ? items.length - 1 : i - 1);
          items[next].focus();
        }
      });
      this._outside = (e) => { if (d.open && !d.contains(e.target)) d.open = false; };
      document.addEventListener("click", this._outside);
    },
    destroy() { document.removeEventListener("click", this._outside); },
  }));

  // popover: a button and the text beside it. Opens on click or keyboard focus, never on
  // hover alone; Escape or leaving closes it.
  // #48: a long Ontology line, cut with Read more (the CSP build takes names, not expressions)
  Alpine.data("readMore", () => ({
    more: false,
    get cut() { return !this.more; },
    get label() { return this.more ? "Show less" : "Read more"; },
    toggle() { this.more = !this.more; },
  }));
  // #107: a line changed in place (the floor on The business): Change opens its form, the amount
  // selected; Cancel or Escape closes it
  Alpine.data("inlineEdit", () => ({
    editing: false,
    get shown() { return !this.editing; },
    open() {
      this.editing = true;
      this.$nextTick(() => {
        const i = this.$root.querySelector("input:not([type=hidden])");
        if (i) { i.focus(); i.select(); }
      });
    },
    close() { this.editing = false; },
  }));
  Alpine.data("popover", () => ({
    init() {
      const btn = this.$el.querySelector("button");
      const body = this.$el.querySelector("[role=tooltip]");
      if (!btn || !body) return;
      const set = (on) => {
        body.hidden = !on;
        btn.setAttribute("aria-expanded", on ? "true" : "false");
        btn.classList.toggle("is-open", on);
      };
      set(false);
      // M15.7b: data-pop-hover also opens on hover where there is a mouse; a short delay on the
      // way out lets the pointer reach the card and its link. A click while hovering keeps it open.
      let hovered = false;
      let timer = 0;
      if (this.$el.hasAttribute("data-pop-hover") && window.matchMedia("(hover: hover)").matches) {
        this.$el.addEventListener("mouseenter", () => { clearTimeout(timer); hovered = true; set(true); });
        this.$el.addEventListener("mouseleave", () => {
          hovered = false;
          timer = setTimeout(() => { if (!this.$el.contains(document.activeElement)) set(false); }, 150);
        });
      }
      btn.addEventListener("click", () => set(hovered ? true : body.hidden));
      body.querySelectorAll("[data-pop-close]").forEach((x) => x.addEventListener("click", () => { set(false); btn.focus(); }));
      btn.addEventListener("focus", () => { if (btn.matches(":focus-visible")) set(true); });
      this.$el.addEventListener("focusout", (e) => { if (!this.$el.contains(e.relatedTarget)) set(false); });
      this.$el.addEventListener("keydown", (e) => { if (e.key === "Escape" && !body.hidden) { e.stopPropagation(); set(false); btn.focus(); } });
      document.addEventListener("click", (e) => { if (!this.$el.contains(e.target)) set(false); });
    },
  }));

  // tabs: a bar of links. Left/Right, Home and End move between them.
  Alpine.data("tabs", () => ({
    init() {
      const bar = this.$el;
      bar.addEventListener("keydown", (e) => {
        const tabs = [...bar.querySelectorAll(".tab")];
        const i = tabs.indexOf(document.activeElement);
        if (i < 0) return;
        const to = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: (i - 1 + tabs.length) % tabs.length, Home: 0, End: tabs.length - 1 }[e.key];
        if (to === undefined) return;
        e.preventDefault();
        tabs[to].focus();
      });
    },
  }));
});

// ---------------------------------------------------------------------------------------------
// M12 · Panels open and close without a reload. A link that changes the panel on the same page
// (a ?panel= link, a finding, a tab or step inside a panel, the close link) fetches the page,
// swaps #main and #overlay, and pushes the URL. The panel slides in when it opens and out when
// it closes; a direct load (refresh, shared link) shows it with no slide. Anything else, or any
// failure, is an ordinary navigation.
const REDUCED = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const OPEN_PANEL = ".panel.wide:not(.in-page), .panel.chat:not(.in-page)";
const seg = (path) => path.split("/")[1] || "";
const isPanelUrl = (u) => u.searchParams.has("panel") || u.pathname.includes("/finding/");

// The finding panel review (owner, 7 Dec 2026):
// - a panel or tab request asks for the panel alone (X-Othor-Panel: overlay) when the page under
//   it stays as it is, so only #overlay comes back and is swapped (item 20);
// - a finding opened from another page (Home, the Action plan, a forecast) opens over that page in
//   place (X-Othor-Over names it); closing it, Escape or Back returns there as it was (item 4);
// - a tab switch replaces the history entry, so Back closes the panel, and focus stays on the tab
//   (item 13);
// - the panel slides in at once with what the card already knows and a quiet body (item 14).
const isFindingUrl = (u) => /\/finding\/[^/]+$/.test(u.pathname);
let over = null;  // {origin, saved, dirty}: a finding panel open over another page
let mainUrl = location.pathname + location.search;  // the page #main was drawn for

function panelLink(a, e) {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return false;
  if (!a.href || a.target || a.hasAttribute("download") || a.hasAttribute("data-no-panel")) return false;
  if (!window.fetch || !window.DOMParser || !document.getElementById("main")) return false;
  const u = new URL(a.href, location.href);
  const here = new URL(location.href);
  if (u.origin !== here.origin || seg(u.pathname) !== seg(here.pathname)) return false;
  if (u.pathname === here.pathname && u.search === here.search && u.hash) return false;  // an anchor
  return a.hasAttribute("data-panel") || isPanelUrl(u) || isPanelUrl(here) || !!a.closest(OPEN_PANEL + ", .scrim");
}

// a Sweep finding asked for from another page: it opens over that page (item 4)
function overLink(a, e) {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return false;
  if (!a.href || a.target || a.hasAttribute("download") || a.hasAttribute("data-no-panel")) return false;
  if (!window.fetch || !window.DOMParser || !document.getElementById("main") || !document.getElementById("overlay")) return false;
  const u = new URL(a.href, location.href);
  if (u.origin !== location.origin) return false;
  // 0.53.1: a goal row's panel (data-over) opens over the Action plan or Home in place, as a finding's
  if (a.hasAttribute("data-over")) return u.pathname !== location.pathname;
  return seg(u.pathname) === "sweep" && isFindingUrl(u) && seg(location.pathname) !== "sweep";
}

function finish(el, cls) {
  return new Promise((done) => {
    if (!el || REDUCED()) return done();
    let over = false;
    const end = () => { if (!over) { over = true; el.classList.remove(cls); done(); } };
    el.addEventListener("animationend", end, { once: true });
    setTimeout(end, 400);
    el.classList.add(cls);
  });
}

// what the card a panel link sits in already knows: its tags, title and money (item 14)
function panelSkeleton(a) {
  const ov = document.getElementById("overlay");
  const tpl = document.getElementById("panel-skeleton");
  if (!ov || !tpl || document.querySelector(OPEN_PANEL)) return false;
  const card = a.closest("article, li, tr, .brief-item, .db-row, [data-card]");
  const node = tpl.content.cloneNode(true);
  const title = (card && card.querySelector(".finding-title, .item-title, .title, h3")) || a;
  const words = (title.textContent || "").trim();
  node.querySelector("[data-skel-title]").textContent = words && words.length < 200 ? words : "";
  const tags = card && card.querySelector(".panel-tags");
  if (tags) node.querySelector("[data-skel-tags]").replaceWith(tags.cloneNode(true));
  const money = card && card.querySelector(".finding-money, .money");
  if (money) node.querySelector("[data-skel-money]").textContent = money.textContent.trim();
  ov.replaceChildren(node);
  const panel = ov.querySelector(".panel");
  finish(panel, "is-entering");
  finish(ov.querySelector(".scrim"), "is-entering");
  return true;
}

// 0.61 (speed): a Home side panel (Ask Othor AI, System Health, tutorials) opened over Home as it
// was drawn comes back alone too, so Home isn't drawn again; closing it then asks for nothing
const homePanel = (u) => u.pathname === "/home" && u.searchParams.has("panel") && mainUrl === "/home";

// the panel's own requests: the panel alone, and over which page when it isn't its own
function panelHeaders(u) {
  const h = { "X-Othor-Panel": isFindingUrl(u) || homePanel(u) ? "overlay" : "1" };
  if (over) h["X-Othor-Over"] = over.origin;
  return h;
}

function overlayOnly(doc, before, opts) {
  const newOv = doc.getElementById("overlay");
  document.dispatchEvent(new CustomEvent("othor:beforeswap"));  // #324: tab bars keep their place
  document.getElementById("overlay").replaceWith(newOv);
  if (doc.title) document.title = doc.title;
  if (window.htmx) htmx.process(newOv);
  timeToasts(document);
  document.dispatchEvent(new CustomEvent("othor:swapped"));
  const panel = document.querySelector(OPEN_PANEL);
  if (panel && !before) {
    finish(panel, "is-entering");
    finish(document.querySelector(".scrim"), "is-entering");
  }
  panelFocus(panel, opts);
}

function panelFocus(panel, opts) {
  if (!panel) return;
  // a tab chosen from the tab bar keeps focus there, on the tab now shown (item 13)
  if (opts && opts.tab) {
    const on = panel.querySelector(`${opts.tab} a[href="${CSS.escape(opts.href)}"]`) || panel.querySelector(`${opts.tab} .is-on`);
    if (on) { on.focus({ preventScroll: true }); return; }
  }
  if (!panel.contains(document.activeElement)) {
    panel.setAttribute("tabindex", "-1");
    (panel.querySelector("[autofocus]") || panel).focus({ preventScroll: true });
  }
}

let panelOpener = null;
async function panelGo(url, push, opts) {
  const u = new URL(url, location.href);
  let r;
  try {
    r = await fetch(url, { credentials: "same-origin", headers: panelHeaders(u) });
  } catch (_) { location.href = url; return; }
  const landed = new URL(r.url || url, location.href);
  if (!r.ok || seg(landed.pathname) !== seg(location.pathname)) { location.href = url; return; }
  const doc = new DOMParser().parseFromString(await r.text(), "text/html");
  const main = doc.getElementById("main");
  const before = document.querySelector(OPEN_PANEL);
  const state = over ? { othorPanel: true, over: over.origin } : { othorPanel: true };
  if (!main && doc.getElementById("overlay")) {  // the panel alone (item 20)
    overlayOnly(doc, before, opts);
    if (push) history.pushState({ ...state, opened: true }, "", landed.pathname + landed.search);
    else if (opts && opts.replace) history.replaceState({ ...state, opened: !!(history.state && history.state.opened) }, "", landed.pathname + landed.search);
    return;
  }
  if (!main || over) { location.href = url; return; }  // a whole page while over another: go there
  const after = doc.querySelector(OPEN_PANEL);
  if (before && !after) {
    await Promise.all([finish(before, "is-leaving"), finish(document.querySelector(".scrim"), "is-leaving")]);
  }
  const y = window.scrollY;
  document.dispatchEvent(new CustomEvent("othor:beforeswap"));  // #324: tab bars keep their place
  document.getElementById("main").replaceWith(main);
  mainUrl = landed.pathname + landed.search;
  const ov = document.getElementById("overlay");
  const newOv = doc.getElementById("overlay");
  if (ov && newOv) ov.replaceWith(newOv);
  const fold = document.getElementById("fold");
  const newFold = doc.getElementById("fold");
  if (fold && newFold) fold.replaceWith(newFold);
  if (doc.title) document.title = doc.title;
  // the same page keeps its own #state (What to do's tab) when a panel opens or closes over it
  const hash = landed.hash || (landed.pathname === location.pathname ? location.hash : "");
  const opened = !!doc.querySelector(OPEN_PANEL) && !before;
  if (push) history.pushState({ othorPanel: true, opened }, "", landed.pathname + landed.search + hash);
  else if (opts && opts.replace) history.replaceState({ othorPanel: true, opened: !!(history.state && history.state.opened) }, "", landed.pathname + landed.search + hash);
  window.scrollTo(0, y);
  if (window.htmx) { htmx.process(main); if (newOv) htmx.process(newOv); }
  timeToasts(document);
  dropToastParam();
  document.dispatchEvent(new CustomEvent("othor:swapped"));
  const panel = document.querySelector(OPEN_PANEL);
  if (panel && !before) {
    finish(panel, "is-entering");
    finish(document.querySelector(".scrim"), "is-entering");
  }
  if (panel) panelFocus(panel, opts);
  else if (panelOpener) {
    const back = document.querySelector(`#main a[href="${CSS.escape(panelOpener)}"]`);
    if (back) back.focus({ preventScroll: true });
    panelOpener = null;
  }
}

// a panel closed with nothing changed under it: the page stays as it is, no request (item 20)
async function panelCloseHere(href, popped) {
  const panel = document.querySelector(OPEN_PANEL);
  await Promise.all([finish(panel, "is-leaving"), finish(document.querySelector(".scrim"), "is-leaving")]);
  document.dispatchEvent(new CustomEvent("othor:beforeswap"));
  const ov = document.getElementById("overlay");
  ov.querySelectorAll(".scrim, .panel.wide, .panel.chat, dialog.add-brief, dialog").forEach((x) => x.remove());
  if (!popped) history.pushState({ othorPanel: true }, "", href);
  document.dispatchEvent(new CustomEvent("othor:swapped"));
  if (panelOpener) {
    const back = document.querySelector(`#main a[href="${CSS.escape(panelOpener)}"]`);
    if (back) back.focus({ preventScroll: true });
    panelOpener = null;
  }
}

async function overOpen(url, push, origin) {
  const ov = document.getElementById("overlay");
  if (!over) over = { origin: origin || location.pathname + location.search + location.hash, saved: ov.innerHTML, dirty: false };
  let r;
  try {
    r = await fetch(url, { credentials: "same-origin", headers: { "X-Othor-Panel": "overlay", "X-Othor-Over": over.origin } });
  } catch (_) { over = null; location.href = url; return; }
  const doc = new DOMParser().parseFromString(await r.text(), "text/html");
  if (!r.ok || doc.getElementById("main") || !doc.getElementById("overlay")) { over = null; location.href = url; return; }
  const landed = new URL(r.url || url, location.href);
  overlayOnly(doc, document.querySelector(OPEN_PANEL));
  if (push) history.pushState({ othorPanel: true, over: over.origin }, "", landed.pathname + landed.search);
}

async function overClose() {
  const o = over;
  over = null;
  if (o.dirty) { location.href = o.origin; return; }  // something changed under it: the page again
  const panel = document.querySelector(OPEN_PANEL);
  await Promise.all([finish(panel, "is-leaving"), finish(document.querySelector(".scrim"), "is-leaving")]);
  document.dispatchEvent(new CustomEvent("othor:beforeswap"));
  const ov = document.getElementById("overlay");
  ov.innerHTML = o.saved;
  if (window.htmx) htmx.process(ov);
  document.dispatchEvent(new CustomEvent("othor:swapped"));
  const back = panelOpener && document.querySelector(`a[href="${CSS.escape(panelOpener)}"]`);
  if (back) back.focus({ preventScroll: true });
  panelOpener = null;
}

const panelOpening = new WeakSet();  // panel links whose panel is opening now
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href]");
  // a link that opens a dialog (M15.3: Add to a brief) keeps its href only as the no-JS fallback
  if (!a || a.hasAttribute("data-dialog-open")) return;
  // an open panel over another page: its close (×, the scrim) goes back to that page (item 4)
  if (over && (a.matches('.scrim, [aria-label="Close"]') && a.closest("#overlay")) && !e.metaKey && !e.ctrlKey) {
    e.preventDefault();
    if (history.state && history.state.over) history.back(); else overClose();
    return;
  }
  if (over ? panelLink(a, e) : overLink(a, e)) {
    if (!over) {
      e.preventDefault();
      if (panelOpening.has(a)) return;
      panelOpener = a.getAttribute("href");
      panelOpening.add(a);
      over = { origin: location.pathname + location.search + location.hash, saved: document.getElementById("overlay").innerHTML, dirty: false };
      panelSkeleton(a);
      overOpen(a.href, true).finally(() => panelOpening.delete(a));
      return;
    }
  }
  if (!panelLink(a, e)) return;
  e.preventDefault();
  // 0.43.3 (1 Dec live check): a second click on a panel link while its panel opens does
  // nothing. #237: no cursor or dimming of its own; panels open as every in-place swap does.
  if (panelOpening.has(a)) return;
  const open = document.querySelector(OPEN_PANEL);
  const u = new URL(a.href, location.href);
  // closing a panel this page opened: Back, so Back afterwards leaves the page, never reopens the
  // panel (item 13); with nothing changed under it, no request (item 20)
  if (open && !over && a.matches('.scrim, [aria-label="Close"]')) {
    if (history.state && history.state.opened) { history.back(); return; }
    if (u.pathname + u.search === mainUrl) { panelCloseHere(u.pathname + u.search); return; }
  }
  const tabBar = a.closest(".pane-tabs, .detail-switch");
  const opts = open && tabBar ? { replace: true, tab: tabBar.classList.contains("detail-switch") ? ".detail-switch" : ".pane-tabs", href: a.getAttribute("href") } : null;
  if (!open) {
    panelOpener = a.getAttribute("href");
    if (isFindingUrl(u)) panelSkeleton(a);
  }
  panelOpening.add(a);
  panelGo(a.href, !opts, opts).finally(() => panelOpening.delete(a));
});
window.addEventListener("popstate", (e) => {
  // othor.ai's feature popup opens and closes itself (the website's site.js, when it is loaded)
  if (window.fxHandlesPop && window.fxHandlesPop()) return;
  if (over && !(e.state && e.state.over)) { overClose(); return; }  // Back to the page under it
  if (e.state && e.state.over && seg(location.pathname) === "sweep" && seg(new URL(e.state.over, location.href).pathname) !== "sweep" && document.getElementById("main")) {
    if (!over) over = { origin: e.state.over, saved: document.getElementById("overlay").innerHTML, dirty: false };
    overOpen(location.href, false, e.state.over);
    return;
  }
  // Back from a panel to the page under it, unchanged: the panel goes, nothing is fetched
  if (document.querySelector(OPEN_PANEL) && location.pathname + location.search === mainUrl) {
    panelCloseHere(mainUrl, true);
    return;
  }
  if (e.state && e.state.othorPanel) panelGo(location.href, false);
});
document.addEventListener("DOMContentLoaded", () => {
  if (!history.state) history.replaceState({ othorPanel: true }, "");
});

// Escape closes the open panel (its close link); Tab stays inside the 680 px panel, which is
// modal (the scrim); the 480 px chat leaves the page live.
document.addEventListener("keydown", (e) => {
  const panel = document.querySelector(OPEN_PANEL);
  if (!panel) return;
  if (e.key === "Escape" && !e.defaultPrevented) {
    const close = panel.querySelector('a[aria-label="Close"][href]') || document.querySelector('a.scrim[href]');
    if (close) { e.preventDefault(); close.click(); }
    return;
  }
  if (e.key !== "Tab" || !panel.classList.contains("wide")) return;
  const items = [...panel.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
    .filter((x) => x.offsetParent !== null);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (!panel.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
  else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});

// ---------------------------------------------------------------------------------------------
// M12b · Actions happen in place (docs/07). A form marked data-inplace (the action_form macro)
// posts with fetch, follows the server's redirect, and swaps #main, #overlay and the website's top
// fold (#fold, where an inner page's heading sits) from the page it
// lands on: nothing reloads, the scroll position stays, every count updates with it. The row the
// action came from fades out first; focus goes to the row now in its place (or the next one).
// A failure comes back as the 9a toast (X-Othor-Toast); landing in another area is an ordinary
// navigation. Without JavaScript the form is the same plain post.
const ROW = "[data-row]";

function rowSpot(form) {
  const row = form.closest(ROW);
  const list = row && row.closest("[data-rows]");
  if (!row || !list) return null;
  const rows = [...list.querySelectorAll(ROW)];
  const label = list.closest("[aria-label]");
  return { row, index: rows.indexOf(row), list: label ? label.getAttribute("aria-label") : null };
}

// A form marked data-keep-focus (Summary's controls, M16.3) keeps focus on the control the owner
// used, found again by its name (and value, for a radio) after the redraw.
function keepFocus(e) {
  const f = e.target.form;
  if (f && f.hasAttribute("data-keep-focus") && e.target.name) f._lastFocus = [e.target.name, e.target.value, e.target.type];
}
document.addEventListener("focusin", keepFocus);
document.addEventListener("change", keepFocus, true);

function focusSpot(spot, form) {
  let target = null;
  if (form._lastFocus) {
    const [name, value, type] = form._lastFocus;
    const sel = `form[action="${CSS.escape(form.getAttribute("action") || "")}"] [name="${CSS.escape(name)}"]` +
      (type === "radio" ? `[value="${CSS.escape(value)}"]` : "");
    target = document.querySelector(sel);
  }
  if (!target && spot) {
    const scope = spot.list ? document.querySelector(`[aria-label="${CSS.escape(spot.list)}"]`) : document;
    const rows = scope ? [...scope.querySelectorAll(ROW)] : [];
    const row = rows[Math.min(spot.index, rows.length - 1)];
    if (row) target = row.querySelector("button:not([disabled]), a[href], input:not([type=hidden])");
  }
  if (!target && form.closest("#overlay")) {
    const panel = document.querySelector(OPEN_PANEL);
    target = panel && panel.querySelector("button:not([disabled]), input:not([type=hidden]):not([disabled])");
  }
  if (!target) {
    target = document.querySelector("#main h1") || document.querySelector("#fold h1");
    if (target) target.setAttribute("tabindex", "-1");
  }
  if (target) target.focus({ preventScroll: true });
}

// Picks the owner made but hasn't saved (a radio in another form on the page) survive the redraw
// an in-place action brings (#20: pick an answer, Set aside another question, the pick was lost).
// Only a group the server left unanswered gets its pick back: what the server says still wins.
function unsavedPicks(form) {
  const picks = [];
  for (const scope of [document.getElementById("main"), document.getElementById("overlay")]) {
    if (!scope) continue;
    scope.querySelectorAll('input[type="radio"]:checked').forEach((el) => {
      if (el.name && el.form !== form && !el.defaultChecked) picks.push([el.name, el.value]);
    });
  }
  return picks;
}

function restorePicks(picks) {
  for (const [name, value] of picks) {
    const group = [...document.querySelectorAll(`input[type="radio"][name="${CSS.escape(name)}"]`)];
    if (!group.length || group.some((el) => el.checked)) continue;
    const el = group.find((x) => x.value === value);
    if (el) { el.checked = true; el.dispatchEvent(new Event("change", { bubbles: true })); }
  }
}

// a chat question that landed on another conversation than the address names (a new chat's first
// question gets its own: the route adds ?c=)
function chatMoved(action, landed) {
  const c = landed.searchParams.get("c");
  return !!c && new URL(action).pathname === "/othor/reply" && c !== new URL(location.href).searchParams.get("c");
}

async function inplaceSubmit(form, submitter) {
  const spot = rowSpot(form);
  const picks = unsavedPicks(form);
  const data = new FormData(form, submitter);
  // a file upload keeps its multipart body; everything else posts as a plain form
  const body = form.enctype === "multipart/form-data" ? data : new URLSearchParams(data);
  form.setAttribute("aria-busy", "true");
  if (submitter) submitter.disabled = true;
  const leaving = spot && !REDUCED() ? finish(spot.row, "is-leaving") : Promise.resolve();
  // a button with its own formaction (New brief's Create) posts there, as the plain form would
  // the attribute, never `form.action`: a field named "action" (Edit brief's buttons) shadows it
  const own = new URL(form.getAttribute("action") || location.href, location.href).href;
  const action = submitter && submitter.hasAttribute("formaction") ? submitter.formAction : own;
  let r;
  try {
    r = await fetch(action, {
      method: "POST",
      body,
      credentials: "same-origin",
      // a finding panel open over another page answers with itself alone (the finding panel
      // review, item 4): the page under it is drawn again when the panel closes
      headers: over ? { "X-Othor-Inplace": "1", "X-Othor-Over": over.origin } : { "X-Othor-Inplace": "1" },
    });
  } catch (_) {
    form.removeAttribute("aria-busy");
    if (submitter) submitter.disabled = false;
    if (spot) spot.row.classList.remove("is-leaving");
    busyEnd(form);
    document.dispatchEvent(new CustomEvent("htmx:sendError"));
    return;
  }
  const text = await r.text();
  if (r.headers.get("X-Othor-Toast") === "1") {
    form.removeAttribute("aria-busy");
    if (submitter) submitter.disabled = false;
    if (spot) spot.row.classList.remove("is-leaving");
    busyEnd(form);
    toastDock().innerHTML = text;
    return;
  }
  const landed = new URL(r.url || action, location.href);
  const doc = new DOMParser().parseFromString(text, "text/html");
  const main = doc.getElementById("main");
  if (over && r.ok && !main && doc.getElementById("overlay")) {  // the panel over another page
    over.dirty = true;
    busyEnd(form);
    overlayOnly(doc, document.querySelector(OPEN_PANEL));
    history.replaceState({ othorPanel: true, over: over.origin }, "", landed.pathname + landed.search);
    return;
  }
  if (!r.ok || !main || seg(landed.pathname) !== seg(location.pathname)) {
    location.href = landed.href;
    return;
  }
  await leaving;
  const y = window.scrollY;
  const was = document.getElementById("main");
  const tall = was.offsetHeight;
  // #347: the browser's scroll anchoring moved the page 18 px after the swap (it anchors on a row
  // the swap replaced); our own scrollTo keeps the place, so anchoring is off until the owner
  // scrolls again
  const html = document.documentElement;
  html.style.overflowAnchor = "none";
  const anchorBack = () => {
    html.style.overflowAnchor = "";
    for (const t of ["wheel", "touchstart", "keydown"]) removeEventListener(t, anchorBack, true);
  };
  for (const t of ["wheel", "touchstart", "keydown"]) addEventListener(t, anchorBack, { capture: true, passive: true });
  document.dispatchEvent(new CustomEvent("othor:beforeswap"));  // #324: tab bars keep their place
  was.replaceWith(main);
  mainUrl = landed.pathname + landed.search;
  // a row that comes back a few px shorter (Undo in its place) must not pull a page scrolled to
  // its end up: the page keeps its height until the next swap
  if (main.offsetHeight < tall) main.style.minHeight = `${tall}px`;
  const ov = document.getElementById("overlay");
  const newOv = doc.getElementById("overlay");
  if (ov && newOv) ov.replaceWith(newOv);
  const fold = document.getElementById("fold");
  const newFold = doc.getElementById("fold");
  if (fold && newFold) fold.replaceWith(newFold);
  // 0.42: what the header shows of the page follows it (the Business Model's version chip after
  // Apply, Undo, Good when or an accepted suggestion), matched by id
  document.querySelectorAll("[data-follow][id]").forEach((el) => {
    const now = doc.getElementById(el.id);
    if (now) el.replaceWith(now);
  });
  // the top bar's actions (v0.11: Run again now waits there while its run runs)
  const acts = document.getElementById("app-actions");
  const newActs = doc.getElementById("app-actions");
  if (acts && newActs) acts.replaceWith(newActs);
  form._sent = null;  // posted: the line is the chat's now (#235)
  if (document.contains(form)) busyEnd(form);
  if (doc.title) document.title = doc.title;
  // another page of the same area (a new brief's edit page, a replay): its address goes in the
  // history; the same page keeps its address (a refresh shows it without the one-off note)
  // a form marked data-push-url (Forecasts' chips, 21 Nov 2026) keeps its view in the address
  // too, so a refresh or Back shows the same choice
  const push = form.hasAttribute("data-push-url") && landed.search !== location.search;
  if (landed.pathname !== location.pathname || push) {
    history.pushState({ othorPanel: true }, "", landed.pathname + landed.search);
  } else if (chatMoved(action, landed)) {
    // #254 (0.45): a question in Ask Othor AI lands on its conversation (?c=): the address
    // takes it in place, so Back, a refresh, closing and reopening, or another page find it
    history.replaceState({ othorPanel: true }, "", landed.pathname + landed.search + location.hash);
  }
  window.scrollTo(0, y);
  if (window.htmx) { htmx.process(main); if (newOv) htmx.process(newOv); }
  restorePicks(picks);
  focusSpot(spot, form);
  // a long form that is the whole page (data-inplace="top": the website's Contact us and
  // Contributor details) shows its answer: the first field to correct, else the page's top.
  // Keeping the place would leave the reader below a short thank-you, on an empty screen.
  if (form.dataset.inplace === "top") {
    main.style.minHeight = "";
    const wrong = main.querySelector('[aria-invalid="true"], .field-error');
    if (wrong) {
      wrong.scrollIntoView({ block: "center" });
      if (wrong.matches("input, select, textarea")) wrong.focus({ preventScroll: true });
    } else {
      window.scrollTo(0, 0);
    }
  }
  // 0.33.1: a page's own state that lives in the address (What to do's tab) comes back after a swap
  document.dispatchEvent(new CustomEvent("othor:swapped"));
  // #99: a toast the new page brings (Create brief's "created · Undo") goes on its own, and its
  // "?created=" leaves the address, as after a full load or an htmx swap
  timeToasts(document);
  dropToastParam();
}

document.addEventListener("submit", (e) => {
  const form = e.target;
  if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-inplace") || e.defaultPrevented) return;
  if (!window.fetch || !window.DOMParser || !document.getElementById("main")) return;
  if (form.getAttribute("aria-busy") === "true") { e.preventDefault(); return; }
  e.preventDefault();
  inplaceSubmit(form, e.submitter || null);
});

// ---------------------------------------------------------------------------------------------
// v0.11 · A form that waits on Othor AI says so in place (#27: New brief showed nothing while it
// drafted). The submit button with data-busy shows that label ("Drafting…"); the form's
// [data-busy-line] shows the button's data-busy-say, or the form's for any other submit (the
// Change anything line); every button in the form waits. The redraw that comes back replaces
// it all; a failed in-place post puts it back (busyEnd), and so does coming Back to the page.
function busyStart(form, submitter) {
  const own = submitter && submitter.dataset.busy ? submitter : null;
  const say = own ? own.dataset.busySay : form.dataset.busySay;
  if (!own && !say) return;
  if (form._busy) return;
  const was = [];
  form._busy = { own, label: own ? own.textContent : "", was };
  if (own) own.textContent = own.dataset.busy;
  const line = form.querySelector("[data-busy-line]");
  if (line && say) {
    const t = line.querySelector("[data-busy-text]");
    if (t) t.textContent = say;
    line.hidden = false;
  }
  // after the form's data is taken (a disabled button would drop out of it)
  setTimeout(() => {
    if (!form._busy || form._busy.was !== was) return;
    form.querySelectorAll("button").forEach((b) => { if (!b.disabled) { b.disabled = true; was.push(b); } });
  }, 0);
}

function busyEnd(form) {
  if (form._sent) form._sent();  // #235: a chat line that didn't go goes back in its box
  const b = form._busy;
  if (!b) return;
  form._busy = null;
  if (b.own) b.own.textContent = b.label;
  b.was.forEach((x) => { x.disabled = false; });
  const line = form.querySelector("[data-busy-line]");
  if (line) line.hidden = true;
}

document.addEventListener("submit", (e) => {
  const form = e.target;
  if (!(form instanceof HTMLFormElement) || form.getAttribute("aria-busy") === "true") return;
  busyStart(form, e.submitter || null);
}, true);
window.addEventListener("pageshow", (e) => {
  if (e.persisted) document.querySelectorAll("form").forEach(busyEnd);
});
// 0.49: an htmx form whose answer lands beside it (People's line → the draft card below) stays
// on the page; it waits no longer once the answer is in, so the line can be drafted again
document.addEventListener("htmx:afterRequest", (e) => {
  const form = e.detail && e.detail.elt;
  if (form instanceof HTMLFormElement && document.contains(form)) busyEnd(form);
});

// ---------------------------------------------------------------------------------------------
// M12b · A live poll (hx-trigger "every …": the scan, the Sheets check, drafting) waits while
// the owner is doing something inside it: a menu open, a row ticked, a field focused or typed
// in. Swapping the region would throw that away. The poll resumes on its next tick once they're
// done.
function busyIn(region) {
  if (region.querySelector("details[open]")) return true;
  // a box the owner changed (one the server rendered ticked doesn't hold the poll)
  if ([...region.querySelectorAll('input[type="checkbox"]:not([disabled])')].some((x) => x.checked !== x.defaultChecked)) return true;
  const a = document.activeElement;
  if (a && region.contains(a) && a.matches("input:not([type=hidden]), textarea, select")) return true;
  return [...region.querySelectorAll('input[type="search"], input[name="q"], textarea')].some((x) => x.value && x !== a && x.defaultValue !== x.value);
}
document.addEventListener("htmx:beforeRequest", (e) => {
  const elt = e.detail && e.detail.elt;
  if (!elt || !elt.getAttribute) return;
  const trigger = elt.getAttribute("hx-trigger") || "";
  if (!/\bevery\b/.test(trigger)) return;
  if (busyIn(elt)) e.preventDefault();
});

// ---------------------------------------------------------------------------------------------
// M11c · Dialog: any button with data-dialog-open="<id>" opens that <dialog class="dlg"> as a
// modal (the browser keeps focus inside and closes it on Escape); a click on the backdrop closes
// it; focus returns to the button.
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-dialog-open]");
  if (t) {
    const d = document.getElementById(t.dataset.dialogOpen);
    if (d && typeof d.showModal === "function") {
      e.preventDefault();
      d._from = t;
      d.showModal();
    }
    return;
  }
  if (e.target.matches && e.target.matches("dialog.dlg[open]")) e.target.close();  // the backdrop
});
document.addEventListener("close", (e) => {
  if (e.target.matches && e.target.matches("dialog.dlg") && e.target._from) e.target._from.focus();
}, true);

// ---------------------------------------------------------------------------------------------
// v0.11 · Ontology, Tell Othor AI: an example chip (data-tell-fill) fills the input and focuses it,
// with the caret at the end; the owner edits it or presses Enter. Nothing is sent by the chip.
// New brief uses the same: a suggested question fills the form's [data-fill-target] box (and its
// `suggestion` field), a draft row's Change starts the line in the form's Change anything box.
document.addEventListener("click", (e) => {
  const chip = e.target.closest && e.target.closest("[data-tell-fill]");
  if (!chip) return;
  const box = chip.closest(".tell");
  const form = chip.closest("form");
  const input = (box && box.querySelector('input[name="line"], textarea[name="line"]'))
    || (form && form.querySelector('[data-fill-target], .tell input[name="line"]'));
  if (!input) return;
  e.preventDefault();
  const sug = form && "suggestion" in chip.dataset && form.querySelector('input[name="suggestion"]');
  if (sug) sug.value = chip.dataset.suggestion;
  input.value = chip.dataset.tellFill;
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
});

// ---------------------------------------------------------------------------------------------
// M11c · Company step (2a): the settings line. The time zone is taken from the browser when it is
// on the list (else India stays, and the line says so); the line follows the fields as they change.
document.addEventListener("DOMContentLoaded", () => {
  const line = document.querySelector("[data-settings-line]");
  if (!line) return;
  const fy = line.querySelector('select[name="fy"]');
  const tz = line.querySelector("select[data-tz-detect]");
  const cur = line.querySelector('select[name="currency"]');  // M15.6: ₹ or $
  const note = line.querySelector('[data-sl="note"]');
  const text = (sel) => (sel && sel.selectedOptions[0] ? sel.selectedOptions[0].textContent.trim() : "");
  const sync = () => {
    const f = line.querySelector('[data-sl="fy"]');
    const t = line.querySelector('[data-sl="tz"]');
    if (f && fy) f.textContent = text(fy);
    if (t && tz) t.textContent = text(tz);
    const c = line.querySelector('[data-sl="cur"]');
    if (c && cur) {
      let lines = {};
      try { lines = JSON.parse(c.dataset.lines || "{}"); } catch (e) { lines = {}; }
      if (lines[cur.value]) c.textContent = lines[cur.value];
    }
  };
  if (tz) {
    let zone = "";
    try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { zone = ""; }
    const hit = [...tz.options].find((o) => o.value === zone);
    if (hit && tz.value !== zone) {
      tz.value = zone;
      tz.dispatchEvent(new Event("change", { bubbles: true }));
    }
    if (note) {
      note.textContent = hit ? "Time zone taken from your browser." : "We couldn’t detect your time zone, so India time is set. Change it if that’s wrong.";
      note.hidden = false;
    }
  }
  [fy, tz, cur].forEach((s) => s && s.addEventListener("change", sync));
  sync();
});

// ---------------------------------------------------------------------------------------------
// M11c · Panels carry on in place.
// - An answer that holds <span data-panel-go="url"> (Connect's passing test, a scan that just
//   finished) moves the panel there, as a panel link would: no reload.
// - A search (a GET form) inside an open panel loads its results into the panel.
// - An htmx action inside an open panel that answers HX-Redirect (a table's use, its Undo)
//   updates the page in place instead of reloading it.
function goFrom(root) {
  const t = root && root.querySelector && root.querySelector("[data-panel-go]");
  if (!t) return;
  const url = t.getAttribute("data-panel-go");
  t.remove();
  const u = new URL(url, location.href);
  if (document.getElementById("main") && seg(u.pathname) === seg(location.pathname)) panelGo(u.href, true);
  else location.href = u.href;
}
document.addEventListener("htmx:afterSettle", () => goFrom(document));

// #96: a toast says its line and goes: 6 s, or 12 s when it offers Undo or another action; held
// while the pointer or focus is on it. An error toast (Retry) stays. The page's "?created=" that
// brought a toast leaves the address at once, so Back or a reload doesn't show it again.
function timeToasts(root) {
  // a dock that polls (the updated brief's "Sending…", 6 Dec 2026) keeps its toast until it changes
  root.querySelectorAll(".toast-dock:not([hx-trigger*='every']) .toast:not(.err)").forEach((t) => {
    if (t._timed) return;
    t._timed = true;
    let left = t.querySelector("form, .action, button") ? 12000 : 6000;
    let since = Date.now();
    let id = setTimeout(() => t.remove(), left);
    const hold = () => { clearTimeout(id); left -= Date.now() - since; };
    const go = () => {
      if (t.matches(":hover") || t.contains(document.activeElement)) return;
      since = Date.now();
      id = setTimeout(() => t.remove(), Math.max(left, 2000));
    };
    t.addEventListener("pointerenter", hold);
    t.addEventListener("focusin", hold);
    t.addEventListener("pointerleave", go);
    t.addEventListener("focusout", go);
  });
}
function dropToastParam() {
  const u = new URL(location.href);
  // "?created=" (a new brief) and Home's "?suggested=" (a suggestion just dismissed, 20 Nov 2026)
  const once = ["created", "suggested"].filter((k) => u.searchParams.has(k));
  if (!once.length) return;
  once.forEach((k) => u.searchParams.delete(k));
  history.replaceState(history.state, "", u.pathname + (u.search || "") + u.hash);
}
document.addEventListener("DOMContentLoaded", () => { timeToasts(document); dropToastParam(); });
document.addEventListener("htmx:afterSettle", () => { timeToasts(document); dropToastParam(); });
document.addEventListener("DOMContentLoaded", () => goFrom(document));

document.addEventListener("submit", (e) => {
  const form = e.target;
  if (!(form instanceof HTMLFormElement) || e.defaultPrevented) return;
  if ((form.getAttribute("method") || "get").toLowerCase() !== "get" || !form.closest(OPEN_PANEL)) return;
  if (!window.fetch || !document.getElementById("main")) return;
  e.preventDefault();
  const u = new URL(form.getAttribute("action") || location.href, location.href);
  u.search = new URLSearchParams(new FormData(form)).toString();
  panelGo(u.href, true);
});

document.addEventListener("htmx:beforeOnLoad", (e) => {
  const xhr = e.detail && e.detail.xhr;
  const elt = e.detail && e.detail.elt;
  const to = xhr && xhr.getResponseHeader("HX-Redirect");
  if (!to || !elt || !elt.closest || !elt.closest(OPEN_PANEL)) return;
  const u = new URL(to, location.href);
  if (!document.getElementById("main") || seg(u.pathname) !== seg(location.pathname)) return;
  e.preventDefault();
  panelGo(u.href, false);
});

// M15.7 · a dialog's download form (Download PDF): the browser downloads the file; the dialog
// closes once the request is on its way, and the page stays as it was
document.addEventListener("submit", (e) => {
  const f = e.target;
  if (!f.matches || !f.matches("form[data-dialog-submit]")) return;
  const d = f.closest("dialog");
  if (d) setTimeout(() => d.close(), 0);
});

// #63 (owner, 14 Nov 2026): a menu click shows the new page's menu item as current at once and
// the main panel's loading view (#main-skeleton) until the page arrives. A modified click (new
// tab) is left alone; coming Back to this page puts its content back.
(function () {
  let saved = null;
  document.addEventListener("click", (e) => {
    const a = e.target.closest(".side a.nav-item");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.target && a.target !== "_self") return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search)) return;
    document.querySelectorAll(".side .is-on").forEach((x) => { x.classList.remove("is-on"); x.removeAttribute("aria-current"); });
    a.classList.add("is-on");
    a.setAttribute("aria-current", "page");
    const main = document.getElementById("main");
    // Home review #20 (owner, 7 Dec 2026): the page's own skeleton when it has one
    const tpl = document.getElementById("main-skeleton-" + (a.dataset.skel || "")) || document.getElementById("main-skeleton");
    if (main && tpl) {
      saved = main.innerHTML;
      main.replaceChildren(tpl.content.cloneNode(true));
    }
  });
  window.addEventListener("pageshow", (e) => {
    if (e.persisted && saved !== null) { location.reload(); }
  });
})();

// 0.28.4 (owner, 19 Nov 2026): the Othor AI chat opens at its end, the latest answer just above
// the reply box, however it arrives (a direct load, the panel sliding in, a reply swapped in).
// The Ask Othor AI panel (0.45) opens at its newest question instead (below).
(function () {
  const toEnd = (root) => {
    const els = root.matches && root.matches("[data-at-end]") ? [root] : root.querySelectorAll ? root.querySelectorAll("[data-at-end]") : [];
    els.forEach((el) => { el.scrollTop = el.scrollHeight; });
  };
  // #255/#256 (0.45): the Ask Othor AI panel's thread follows one rule, whenever a question or
  // an answer lands (a direct load, the panel opening, the question sent, a slow answer from the
  // poll, a quick one in the redraw): the newest question at the top, its answer below it. The
  // poll's working line changing in place doesn't move the thread.
  const toQuestion = (th) => {
    const qs = th.querySelectorAll(":scope > .msg-user");
    const q = qs[qs.length - 1];
    if (!q) return;
    const pad = parseFloat(getComputedStyle(th).paddingTop) || 0;
    th.scrollTop += q.getBoundingClientRect().top - th.getBoundingClientRect().top - pad;
  };
  // #274 (0.47): an answer arrives, it doesn't jump in: the question stays where it is, the
  // working line gives way to the answer with a short fade and rise, its chart's bars grow from
  // their zero line, its table's rows fade in one after another, and the thread scrolls
  // smoothly when the answer's start is out of view. Reduced motion: at once, nothing moves
  // (the CSS drops the animations; the scroll is instant).
  const arrive = (n) => {
    const root = document.documentElement;
    if (!root.dataset.asking || !n.querySelector || n.querySelector(".ans-working")) return;
    const all = n.matches(".ans") ? [n] : n.querySelectorAll(".ask-thread .ans, .oc-thread .ans");
    const ans = all[all.length - 1];
    if (!ans) return;
    delete root.dataset.asking;
    if (REDUCED()) return;
    ans.querySelectorAll(".ans-table tbody tr").forEach((tr, i) => tr.style.setProperty("--i", String(Math.min(i, 12))));
    ans.querySelectorAll(".ans-chart svg").forEach((svg) => {
      const bars = [...svg.querySelectorAll("rect")].map((r) => {
        const b = { r, x: +r.getAttribute("x") || 0, y: +r.getAttribute("y") || 0, w: +r.getAttribute("width") || 0, h: +r.getAttribute("height") || 0 };
        b.across = b.w >= b.h;
        return b;
      }).filter((b) => b.w > 0 && b.h > 0 && r0(b));
      // the zero line: the edge most bars share
      const count = new Map();
      bars.forEach((b) => (b.across ? [b.x, b.x + b.w] : [b.y, b.y + b.h]).forEach((v) => {
        const k = `${b.across ? "x" : "y"}${Math.round(v)}`;
        count.set(k, (count.get(k) || 0) + 1);
      }));
      bars.forEach((b) => {
        const [lo, hi] = b.across ? [b.x, b.x + b.w] : [b.y, b.y + b.h];
        const a = b.across ? "x" : "y";
        const end = (count.get(a + Math.round(hi)) || 0) > (count.get(a + Math.round(lo)) || 0);
        b.r.style.transformOrigin = b.across ? (end ? "right center" : "left center") : (end ? "center bottom" : "center top");
        b.r.classList.add(b.across ? "ans-grow-x" : "ans-grow-y");
      });
    });
    ans.classList.add("is-arriving");
    const th = ans.closest("[data-at-question], .oc-thread");
    if (th) {
      const top = ans.getBoundingClientRect().top - th.getBoundingClientRect().top;
      if (top > th.clientHeight - 96) th.scrollTo({ top: th.scrollTop + top - 24, behavior: "smooth" });
    }
  };
  const r0 = (b) => !(b.r.getAttribute("fill") === "none" || b.r.closest("defs, clipPath"));
  const landed = (n) => { place(n); arrive(n); };
  const place = (n) => {
    if (n.matches("[data-at-question]")) return toQuestion(n);
    n.querySelectorAll("[data-at-question]").forEach(toQuestion);
    const th = n.parentElement && n.parentElement.closest("[data-at-question]");
    if (th && n.matches(".ans, .msg-user")) toQuestion(th);
  };
  const start = () => {
    toEnd(document);
    document.querySelectorAll("[data-at-question]").forEach(toQuestion);
    new MutationObserver((list) => {
      list.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) { toEnd(n); landed(n); } }));
    }).observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();

// 0.32.1 (#106, owner 21 Nov 2026): tabs over panes of one page (Settings). A click shows its pane
// in place and the address keeps ?tab=, so a refresh, a save's reload or a shared link opens the
// same tab; a link to something inside a hidden pane (/settings#licence) opens that pane.
(function () {
  const show = (bar, key, keep) => {
    const tabs = [...bar.querySelectorAll("[data-tab]")];
    if (!tabs.some((t) => t.dataset.tab === key)) return;
    tabs.forEach((t) => {
      const on = t.dataset.tab === key;
      t.classList.toggle("is-on", on);
      if (on) t.setAttribute("aria-current", "page");
      else t.removeAttribute("aria-current");
    });
    document.querySelectorAll("[data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== key; });
    if (keep) {
      const u = new URL(location.href);
      u.searchParams.set("tab", key);
      history.replaceState(history.state, "", u.pathname + u.search);
    }
  };
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("[data-pane-tabs] [data-tab]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    show(a.closest("[data-pane-tabs]"), a.dataset.tab, true);
  });
  const fromHash = () => {
    const bar = document.querySelector("[data-pane-tabs]");
    if (!bar || location.hash.length < 2) return;
    const el = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    const pane = el && el.closest("[data-pane]");
    if (pane && pane.hidden) {
      show(bar, pane.dataset.pane, false);
      el.scrollIntoView();
    }
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fromHash);
  else fromHash();
  window.addEventListener("hashchange", fromHash);
})();

// What to do (Morning Brief 2.5, #110): the brief tabs filter the rows in place; the numbers follow
// what is shown, a section with nothing left hides, the address keeps the choice (#Leadership).
// Delegated, so it works after an in-place swap; without JavaScript every row shows.
(function () {
  function show(bar, key) {
    const page = bar.closest("main") || document;
    bar.querySelectorAll("[data-wtd-tab]").forEach((t) => {
      const on = t.dataset.wtdTab === key;
      t.classList.toggle("is-on", on);
      if (on) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current");
    });
    let n = 0;
    page.querySelectorAll("[data-wtd-sec] [data-briefs]").forEach((r) => {
      const on = key === "all" || r.dataset.briefs.split("|").includes(key);
      r.hidden = !on;
      const num = r.querySelector(".db-n");
      if (on && num) num.textContent = ++n;
    });
    page.querySelectorAll("[data-wtd-sec]").forEach((sec) => { sec.hidden = !sec.querySelector("[data-briefs]:not([hidden])"); });
    // #110: a brief's tab shows its line to that brief's own Action plan; All shows none
    page.querySelectorAll("[data-wtd-line]").forEach((l) => { l.hidden = l.dataset.wtdLine !== key; });
  }
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-wtd-tab]");
    if (!t) return;
    e.preventDefault();
    show(t.closest("[data-wtd-tabs]"), t.dataset.wtdTab);
    history.replaceState(null, "", t.dataset.wtdTab === "all" ? location.pathname : "#" + encodeURIComponent(t.dataset.wtdTab));
  });
  // the chosen tab, from the address; again after an in-place swap (a hold, the Watch panel), which
  // redraws every row (0.33.1: the page came back on "All")
  function fromHash() {
    const bar = document.querySelector("[data-wtd-tabs]");
    const key = decodeURIComponent(location.hash.slice(1));
    if (bar && key && bar.querySelector(`[data-wtd-tab="${CSS.escape(key)}"]`)) show(bar, key);
  }
  fromHash();
  document.addEventListener("othor:swapped", fromHash);
})();

// Tab bars wider than the page (owner, 23 Nov 2026): scroll sideways with the wheel or a swipe, a
// fade on the side that has more, the chosen tab in view. Every .tabs bar; again after a swap.
// #324 (owner, 6 Dec 2026): a tab click swaps the page or panel, tab bar and all, and the new bar
// started at the left, so the tab just clicked (scrolled into view) went out of sight. Each bar
// carries data-scroll-key (its tabs' labels and where it sits, unless a template sets its own);
// just before any swap the bars' positions are kept by key, and the bar that comes back with the
// same key takes its position again, then brings its chosen tab into view if it is still hidden.
(function () {
  const kept = new Map();
  const keyOf = (bar) => {
    if (!bar.dataset.scrollKey) {
      const scope = bar.closest("#overlay, #main, #fold");
      const labels = [...bar.querySelectorAll(".tab")].map((t) => t.textContent.trim()).join("|");
      bar.dataset.scrollKey = (scope ? scope.id : "page") + ":" + labels;
    }
    return bar.dataset.scrollKey;
  };
  function keep() {
    kept.clear();
    document.querySelectorAll(".tabs").forEach((bar) => {
      if (bar.scrollWidth > bar.clientWidth + 1) kept.set(keyOf(bar), bar.scrollLeft);
    });
  }
  function inView(bar, on) {
    const b = bar.getBoundingClientRect();
    const t = on.getBoundingClientRect();
    if (t.right > b.right - 1) bar.scrollLeft += t.right - b.right + 32;
    else if (t.left < b.left + 1) bar.scrollLeft -= b.left - t.left + 32;
  }
  function fit(root) {
    root.querySelectorAll(".tabs").forEach((bar) => {
      if (bar.dataset.fit) return;
      bar.dataset.fit = "1";
      const more = () => {
        const max = bar.scrollWidth - bar.clientWidth;
        bar.classList.toggle("more-l", max > 1 && bar.scrollLeft > 1);
        bar.classList.toggle("more-r", max > 1 && bar.scrollLeft < max - 1);
      };
      bar.addEventListener("scroll", more, { passive: true });
      if (window.ResizeObserver) new ResizeObserver(more).observe(bar);
      bar.addEventListener("wheel", (e) => {
        const max = bar.scrollWidth - bar.clientWidth;
        if (max <= 1 || Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
        if ((e.deltaY > 0 && bar.scrollLeft < max - 1) || (e.deltaY < 0 && bar.scrollLeft > 1)) {
          e.preventDefault();
          bar.scrollBy({ left: e.deltaY, behavior: "auto" });
        }
      }, { passive: false });
      bar.addEventListener("click", (e) => {
        const t = e.target.closest(".tab");
        if (t) t.scrollIntoView({ block: "nearest", inline: "nearest" });
      });
      const key = keyOf(bar);
      if (kept.has(key)) { bar.scrollLeft = kept.get(key); kept.delete(key); }
      const on = bar.querySelector(".tab.is-on");
      if (on && bar.scrollWidth > bar.clientWidth + 1) inView(bar, on);
      more();
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => fit(document));
  else fit(document);
  // othor:beforeswap / othor:swapped: the in-place swaps (panels, tabs, actions); htmx's own too
  document.addEventListener("othor:beforeswap", keep);
  document.addEventListener("htmx:beforeSwap", keep);
  document.addEventListener("othor:swapped", () => fit(document));
  document.addEventListener("htmx:afterSettle", () => fit(document));
})();

// 0.40 · Good direction: a select set to "Best within a range" shows the range's two ends; on a
// number's panel a pick saves in place (a range once both ends are in). Delegated, so it works
// after an in-place swap; without JavaScript the ends always show and Save posts the form.
(function () {
  const bothEnds = (form) => [...form.querySelectorAll("[data-dir-end]")].every((i) => i.value.trim() !== "");
  document.addEventListener("change", (e) => {
    const t = e.target;
    if (!t || !t.closest) return;
    if (t.matches("select[data-dir-way]")) {
      const scope = t.closest("tr, form");
      const range = scope && scope.querySelector("[data-dir-range]");
      if (range) range.hidden = t.value !== "range";
      const form = t.closest("form[data-dir-form]");
      if (form && t.value && (t.value !== "range" || bothEnds(form))) form.requestSubmit();
    } else if (t.matches("[data-dir-end]")) {
      const form = t.closest("form[data-dir-form]");
      const way = form && form.querySelector("select[data-dir-way]");
      if (form && way && way.value === "range" && bothEnds(form)) form.requestSubmit();
    }
  });
})();

// 0.43 (Chat 2.0) · The Ask page's conversations column folds to a strip. The choice is kept in
// this browser only, a per-viewer convenience: without storage the column simply starts open.
(function () {
  const KEY = "othor.ask.folded";
  const read = () => { try { return localStorage.getItem(KEY) === "1"; } catch (_) { return false; } };
  const write = (on) => { try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (_) { /* no storage */ } };
  const set = (box, on) => {
    box.classList.toggle("is-folded", on);
    box.querySelectorAll("[data-ask-fold-toggle]").forEach((b) => b.setAttribute("aria-expanded", on ? "false" : "true"));
  };
  const apply = () => document.querySelectorAll("[data-ask-fold]").forEach((box) => set(box, read()));
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ask-fold-toggle]");
    const box = b && b.closest("[data-ask-fold]");
    if (!box) return;
    const on = !box.classList.contains("is-folded");
    set(box, on);
    write(on);
    if (!on && b.hasAttribute("data-ask-search")) { const q = box.querySelector("#ask-q"); if (q) q.focus(); }
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", apply);
  else apply();
  document.addEventListener("othor:swapped", apply);
})();

// 0.43.3 · Ask Othor AI's typing box: Enter sends, Shift+Enter makes a new line (never while an
// input method is composing a word). While a turn runs, Enter waits for it (Stop is the button).
// A draft's Edit puts the box in focus with a few first words; without JavaScript it is a
// label that focuses the box.
(function () {
  document.addEventListener("keydown", (e) => {
    const box = e.target;
    if (!box || !box.matches || !box.matches("textarea[data-enter-send]")) return;
    if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    const form = box.form;
    if (!form || !box.value.trim() || form.querySelector("[data-ask-stop]")) return;
    form.requestSubmit(form.querySelector('button[type="submit"]:not([data-ask-stop])') || undefined);
  });
  // #235: the line sent shows in the chat at once, with a working line under it, and the box
  // empties. A Business Model change waits on Othor AI for many seconds before the panel comes
  // back: with nothing on screen, Enter looked as if it had not sent. After the form's data is
  // taken (the post already carries the line); a failed post puts the line back (busyEnd).
  // #257 (0.45): a pill in the Ask Othor AI panel (a question from last night, an answer's
  // Ask next, a choice, Ask again) shows its question the same way: it carries the line in a
  // hidden field.
  // #261 (0.45): in a new chat the panel turns into the thread at once (the question, the
  // working line, the box at the foot; last night's questions go), as the answer will show it.
  const said = (form) => {
    const box = form.querySelector("textarea[data-enter-send]");
    if (box) return [box, box.value.trim()];
    if (!form.closest(".ask-side") || (form.getAttribute("action") || "") !== "/othor/reply") return [null, ""];
    const hid = form.querySelector('input[type="hidden"][name="text"]');
    return [null, hid ? hid.value.trim() : ""];
  };
  const asThread = (hello) => {
    const thread = document.createElement("div");
    thread.className = "panel-body ask-thread";
    thread.setAttribute("data-at-question", "");
    const foot = document.createElement("div");
    foot.className = "ask-side-foot";
    const start = hello.querySelector("form.ask-box");
    const input = start && start.querySelector("textarea");
    const had = input && document.activeElement === input;
    hello.before(thread, foot);
    hello.style.display = "none";
    if (start) {
      start.classList.remove("is-start");
      foot.append(start);
      if (input) { input.rows = 1; input.placeholder = "Ask a follow-up"; if (had) input.focus({ preventScroll: true }); }
    }
    return [thread, () => {
      if (start) {
        start.classList.add("is-start");
        hello.prepend(start);
        if (input) { input.rows = 2; input.placeholder = "Ask about your business"; }
      }
      thread.remove();
      foot.remove();
      hello.style.display = "";
    }];
  };
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (e.submitter && e.submitter.hasAttribute("data-ask-stop")) return;
    const [box, text] = said(form);
    if (!text) return;
    setTimeout(() => {
      if (form._sent || !document.contains(form)) return;
      const me = document.createElement("p");
      me.className = "msg-user";
      me.textContent = text;
      const wait = document.createElement("div");
      wait.className = "ans-working";
      wait.setAttribute("role", "status");
      wait.setAttribute("aria-live", "polite");
      wait.innerHTML = '<span class="dot" aria-hidden="true"></span><span class="line">Working on it…</span>';
      const scope = form.closest("aside, .panel") || form.parentElement;
      const hello = scope && scope.querySelector(".ask-hello");
      let thread = scope && scope.querySelector(".oc-thread, .ask-thread");
      let undo = null;
      if (!thread && hello) [thread, undo] = asThread(hello);
      if (thread && !thread.contains(form)) thread.append(me, wait);
      else form.before(me, wait);
      document.documentElement.dataset.asking = "1";  // #274: the next answer arrives softly
      if (box) { box.value = ""; box.dispatchEvent(new Event("input", { bubbles: true })); }
      form._sent = () => {
        me.remove();
        wait.remove();
        if (undo) undo();
        if (box && !box.value) { box.value = text; box.dispatchEvent(new Event("input", { bubbles: true })); }
        form._sent = null;
      };
    }, 0);
  });
  // #270 (0.45): while an answer is coming, nothing else in the panel can ask: an earlier
  // answer's pills, choices and Ask again wait (aria-disabled), as Enter already does; Stop still
  // works. They come back when the answer lands. Without JavaScript they post as before.
  const ASKING = 'form[action="/othor/reply"]';
  const running = (panel) => !!panel.querySelector(".ans-working");
  const lock = () => {
    const panel = document.querySelector("#othor-chat.ask-side");
    if (!panel) return;
    const on = running(panel);
    panel.querySelectorAll(`${ASKING} button[type="submit"]:not([data-ask-stop]):not(.ask-send)`).forEach((b) => {
      if (on) { if (!b.hasAttribute("aria-disabled")) b.setAttribute("aria-disabled", "true"); }
      else if (b.hasAttribute("aria-disabled")) b.removeAttribute("aria-disabled");
    });
  };
  window.addEventListener("submit", (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || !form.matches(ASKING)) return;
    const panel = form.closest("#othor-chat.ask-side");
    if (!panel || !running(panel) || (e.submitter && e.submitter.hasAttribute("data-ask-stop"))) return;
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", lock);
  else lock();
  new MutationObserver(lock).observe(document.body, { childList: true, subtree: true });

  // #262 (0.45): the box grows with what is typed (Shift+Enter), up to six lines, then scrolls
  const grow = (t) => {
    t.style.height = "auto";
    t.style.height = `${t.scrollHeight}px`;
  };
  document.addEventListener("input", (e) => {
    if (e.target && e.target.matches && e.target.matches("textarea.ask-box-input")) grow(e.target);
  });
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-tell]");
    if (!t) return;
    const box = document.getElementById(t.getAttribute("for") || "oc-reply");
    if (!box) return;
    e.preventDefault();
    if (!box.value.trim()) box.value = t.dataset.tell;
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  });
})();

// ---------------------------------------------------------------------------------------------
// #254 (0.45) · The open chat is kept in this tab: the top bar's "Ask Othor AI" (on this page or
// another) opens it again, until New chat. Its address (?c=) is the conversation; this only
// remembers which one was open. Nothing goes to the server; without storage it opens New chat.
(function () {
  const KEY = "othor.askChat";
  const read = () => { try { return sessionStorage.getItem(KEY) || ""; } catch (_) { return ""; } };
  const write = (c) => { try { if (c) sessionStorage.setItem(KEY, c); else sessionStorage.removeItem(KEY); } catch (_) { /* no storage */ } };
  const note = () => {
    const p = document.querySelector("#othor-chat.ask-side");
    const c = new URL(location.href).searchParams.get("c");
    if (!p || !c) return;
    if (p.querySelector(".ask-thread")) write(c);
    else if (p.querySelector(".ask-hello")) write("");  // that chat is gone
  };
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;
    if (a.matches(".ask-new-row")) { write(""); return; }
    if (a.closest("#othor-chat")) return;
    const u = new URL(a.href, location.href);
    if (u.origin !== location.origin || u.searchParams.get("subject") !== "ask" || u.searchParams.has("recent")) return;
    const c = read();
    if (c) u.searchParams.set("c", c);
    else u.searchParams.delete("c");
    a.href = u.pathname + u.search + u.hash;
  }, true);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", note);
  else note();
  document.addEventListener("othor:swapped", note);
})();

// #259 (0.45): a page with a side panel open, or one that opens on one (a finding from an Ask
// answer), doesn't cross-fade into the next: two pages' text over each other read as a glitch.
// The leaving page skips its transition; the arriving page's CSS shows it at once.
window.addEventListener("pageswap", (e) => {
  if (e.viewTransition && document.querySelector(OPEN_PANEL)) e.viewTransition.skipTransition();
});

// ---------------------------------------------------------------------------------------------
// 0.45 · The Ask Othor AI panel widens (owner, 3 Dec 2026): drag its left edge, from 440 px to
// 60% of the screen; ← → move it from the keyboard; a double-click puts it back. The width is
// kept in this browser for every page. A phone keeps the full-screen panel (the CSS hides the
// handle). Nothing goes to the server.
(() => {
  const KEY = "othor.askWidth";
  const MIN = 440;
  const root = document.documentElement;
  const max = () => Math.max(MIN, Math.round(window.innerWidth * 0.6));
  const clamp = (w) => Math.min(max(), Math.max(MIN, Math.round(w)));
  const set = (w, keep) => {
    if (w == null) root.style.removeProperty("--ask-w");
    else root.style.setProperty("--ask-w", clamp(w) + "px");
    if (keep) {
      try { if (w == null) localStorage.removeItem(KEY); else localStorage.setItem(KEY, String(clamp(w))); } catch (_) { /* no storage */ }
    }
    document.querySelectorAll(".ask-grip").forEach(label);
  };
  const now = () => { const p = document.querySelector(".panel.chat.oc.ask-side"); return p ? p.getBoundingClientRect().width : MIN; };
  const label = (g) => {
    g.setAttribute("aria-valuemin", String(MIN));
    g.setAttribute("aria-valuemax", String(max()));
    g.setAttribute("aria-valuenow", String(Math.round(now())));
  };
  try { const w = parseInt(localStorage.getItem(KEY) || "", 10); if (w) set(w, false); } catch (_) { /* no storage */ }

  const add = () => {
    document.querySelectorAll(".panel.chat.oc.ask-side:not(.in-page)").forEach((p) => {
      if (p.querySelector(":scope > .ask-grip")) return;
      const g = document.createElement("div");
      g.className = "ask-grip";
      g.tabIndex = 0;
      g.setAttribute("role", "separator");
      g.setAttribute("aria-orientation", "vertical");
      g.setAttribute("aria-label", "Panel width");
      g.innerHTML = "<span aria-hidden=\"true\"></span>";
      p.prepend(g);
      label(g);
    });
  };
  add();
  new MutationObserver(add).observe(document.body, { childList: true, subtree: true });

  document.addEventListener("pointerdown", (e) => {
    const g = e.target.closest(".ask-grip");
    if (!g || e.button !== 0) return;
    e.preventDefault();
    g.setPointerCapture(e.pointerId);
    g.classList.add("is-dragging");
    root.classList.add("ask-resizing");
    const move = (m) => set(window.innerWidth - m.clientX, false);
    const up = () => {
      g.removeEventListener("pointermove", move);
      g.classList.remove("is-dragging");
      root.classList.remove("ask-resizing");
      set(now(), true);
    };
    g.addEventListener("pointermove", move);
    g.addEventListener("pointerup", up, { once: true });
    g.addEventListener("pointercancel", up, { once: true });
  });
  document.addEventListener("dblclick", (e) => { if (e.target.closest(".ask-grip")) set(null, true); });
  document.addEventListener("keydown", (e) => {
    const g = e.target.closest && e.target.closest(".ask-grip");
    if (!g) return;
    const step = e.shiftKey ? 80 : 24;
    if (e.key === "ArrowLeft") set(now() + step, true);
    else if (e.key === "ArrowRight") set(now() - step, true);
    else if (e.key === "Home") set(null, true);
    else if (e.key === "End") set(max(), true);
    else return;
    e.preventDefault();
  });
  window.addEventListener("resize", () => document.querySelectorAll(".ask-grip").forEach(label));
})();

// ---------------------------------------------------------------------------------------------
// 0.50 · Dashboards: its owner drags a card to a new place. A list marked data-drag-list="<form
// id>" holds cards with data-drag-key and data-drag-index (the card's place in the layout); a drop
// on another card of the same list posts the form in place with the card and its new place.
(function () {
  let dragged = null;
  document.addEventListener("dragstart", (e) => {
    const c = e.target instanceof Element ? e.target.closest("[data-drag-key]") : null;
    if (!c) return;
    dragged = c;
    if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
    c.classList.add("is-dragging");
  });
  document.addEventListener("dragover", (e) => {
    if (!dragged || !(e.target instanceof Element)) return;
    const over = e.target.closest("[data-drag-key]");
    if (over && over !== dragged && over.parentElement === dragged.parentElement) e.preventDefault();
  });
  document.addEventListener("drop", (e) => {
    if (!dragged || !(e.target instanceof Element)) return;
    const over = e.target.closest("[data-drag-key]");
    const list = dragged.closest("[data-drag-list]");
    const form = list && document.getElementById(list.dataset.dragList);
    if (!over || over === dragged || !form) return;
    e.preventDefault();
    form.elements.key.value = dragged.dataset.dragKey;
    form.elements.to.value = over.dataset.dragIndex;
    form.requestSubmit();
  });
  document.addEventListener("dragend", () => {
    if (dragged) dragged.classList.remove("is-dragging");
    dragged = null;
  });
})();

/* A link to a hidden section shows it in place, then scrolls to it (Billing & plans' "See plans",
   owner 17 Dec 2026): <a href="#choose" data-unfold> and <section id="choose" hidden>. */
document.addEventListener("click", (e) => {
  const a = e.target instanceof Element && e.target.closest("a[data-unfold]");
  if (!a) return;
  const d = document.getElementById((a.getAttribute("href") || "").slice(1));
  if (!d) return;
  e.preventDefault();
  d.hidden = false;
  if (d.tagName === "DETAILS") d.open = true;
  d.scrollIntoView({ behavior: "smooth", block: "start" });
  history.replaceState(null, "", "#" + d.id);
});
/* Arriving from another page at /billing#choose ("See plans" on a locked page, People, AI usage):
   the hidden section shows (owner, 17 Dec 2026: the plans show only when asked for). */
(() => {
  const open = () => {
    const d = location.hash && document.getElementById(location.hash.slice(1));
    if (d && d.hasAttribute("data-unfold-target") && d.hidden) { d.hidden = false; d.scrollIntoView({ block: "start" }); }
  };
  open();
  window.addEventListener("hashchange", open);
  document.addEventListener("htmx:afterSettle", open);
})();

/* The Detailed Sweep report (0.61.0): a funnel step's chip opens the tests that stopped there, in
   place; "Show all N" shows a table's every row; each step says what went on, on hover; the
   tables' header row stays under the top bar. */
(() => {
  const open = (g) => {
    const d = document.getElementById("sec-" + g);
    if (!d) return;
    d.open = true;
    document.querySelectorAll(".sr-chip[data-g], .sr-g").forEach((x) => {
      x.classList.toggle("on", (x.dataset.g || x.id.slice(4)) === g);
    });
    d.scrollIntoView({ block: "start", behavior: "smooth" });
  };
  document.addEventListener("click", (e) => {
    const t = e.target instanceof Element ? e.target : null;
    if (!t) return;
    const chip = t.closest(".sr-chip[data-g]");
    if (chip) { e.preventDefault(); open(chip.dataset.g); return; }
    const all = t.closest(".sr-all");
    if (all) { all.closest(".sr-g").classList.add("all"); all.remove(); }
  });
  let tip = null;
  document.addEventListener("mouseover", (e) => {
    const b = e.target instanceof Element && e.target.closest(".sr-fc[data-tip]");
    if (!b) { if (tip) tip.hidden = true; return; }
    if (!tip) { tip = document.createElement("div"); tip.className = "sr-tip"; document.body.appendChild(tip); }
    tip.textContent = b.dataset.tip;
    tip.hidden = false;
  });
  document.addEventListener("mousemove", (e) => {
    if (!tip || tip.hidden) return;
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = (e.clientY - tip.offsetHeight - 10) + "px";
  });
  const top = () => {
    if (!document.querySelector(".sr-page")) return;
    const hd = [...document.querySelectorAll("header, .app-header")].find((h) => {
      const p = getComputedStyle(h).position;
      return p === "sticky" || p === "fixed";
    });
    if (hd) document.documentElement.style.setProperty("--sr-top", hd.offsetHeight + "px");
  };
  document.addEventListener("DOMContentLoaded", top);
  document.addEventListener("htmx:afterSettle", top);
})();
