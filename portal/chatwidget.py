"""The round chat button (bottom right of every page) and its small chat window.  Put on the page by middleware.py, only when Claude is switched on
(ANTHROPIC_API_KEY is set) and only for a logged-in person.  What the chat can see is decided on the server (ai_views.chat), not here."""
from django.middleware.csrf import get_token

_CSS = """<style>
#cw-btn{position:fixed;right:14px;bottom:14px;z-index:2147482999;width:52px;height:52px;border-radius:50%;border:0;background:linear-gradient(135deg,#8b5cf6,#5b3fc4);color:#fff;font-size:24px;cursor:pointer;box-shadow:0 6px 18px rgba(91,63,196,.45)}
#cw-box{position:fixed;right:14px;bottom:76px;z-index:2147482999;width:min(360px,calc(100vw - 28px));height:min(70vh,520px);background:#fff;border-radius:20px;box-shadow:0 12px 40px rgba(0,0,0,.3);display:none;flex-direction:column;overflow:hidden;font:14px/1.45 system-ui,sans-serif;color:#1d2733}
#cw-box.on{display:flex}
#cw-head{background:linear-gradient(135deg,#8b5cf6,#5b3fc4);color:#fff;padding:12px 14px;font-weight:700;display:flex;justify-content:space-between;align-items:center}
#cw-head button{background:none;border:0;color:#fff;font-size:18px;cursor:pointer}
#cw-log{flex:1;overflow:auto;padding:10px;background:#f4f7fb}
.cw-m{max-width:88%;padding:9px 12px;border-radius:16px;margin:0 0 9px;white-space:pre-wrap;word-wrap:break-word;line-height:1.5}
#cw-chips{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 10px}
#cw-chips button{border:1px solid #cdbcf5;background:#fff;color:#5b3fc4;border-radius:16px;padding:6px 11px;font:inherit;font-size:13px;cursor:pointer}
.cw-dots span{display:inline-block;width:7px;height:7px;margin:0 2px;border-radius:50%;background:#9a86d9;animation:cwb 1s infinite}.cw-dots span:nth-child(2){animation-delay:.15s}.cw-dots span:nth-child(3){animation-delay:.3s}
@keyframes cwb{0%,80%,100%{opacity:.25}40%{opacity:1}}
.cw-u{background:#6d4fd0;color:#fff;margin-left:auto;border-bottom-right-radius:4px}.cw-a{background:#fff;border:1px solid #e3e9f1;border-bottom-left-radius:4px}.cw-e{background:#fde8e8;color:#b02f2f}
.cw-a a.cw-go{display:block;margin-top:8px;text-align:center;background:#2e9e5b;color:#fff;border-radius:9px;padding:8px;text-decoration:none;font-weight:700}
#cw-row{display:flex;gap:6px;padding:8px;border-top:1px solid #e3e9f1;background:#fff}
#cw-in{flex:1;border:1px solid #e3e9f1;border-radius:10px;padding:8px;font:inherit;min-width:0}
#cw-row button{border:0;border-radius:10px;padding:0 11px;font-size:16px;cursor:pointer;background:#eef3fa;color:#3B73B9}
#cw-send{background:#6d4fd0!important;color:#fff!important;font-weight:700}
#cw-in{border-radius:20px!important;padding:9px 14px!important}
#cw-in{font-size:16px}
@media (max-width:640px){
#cw-box{top:0;left:0;right:0;bottom:0;width:100%;height:100vh;height:100dvh;border-radius:0;box-shadow:none}
#cw-head{padding:12px 14px;padding-top:calc(12px + env(safe-area-inset-top));font-size:16px}
#cw-head button{font-size:30px;line-height:1;padding:0 6px}
#cw-lang{font-size:14px;padding:5px 6px}
#cw-log{padding:12px}
.cw-m{max-width:92%;font-size:16px;padding:10px 12px}
#cw-row{padding:10px;padding-bottom:calc(10px + env(safe-area-inset-bottom));gap:8px}
#cw-in{padding:12px;border-radius:12px}
#cw-row button{min-width:46px;height:46px;font-size:20px;border-radius:12px}
#cw-send{font-size:16px!important;padding:0 16px!important}
.cw-a a.cw-go{padding:12px;font-size:16px}
#cw-btn{right:12px;bottom:12px}
}
@media print{#cw-btn,#cw-box{display:none!important}}
</style>"""

_HTML = """<button id="cw-btn" type="button" title="Ask Claude" aria-label="Ask Claude">&#10024;</button>
<div id="cw-box" data-token="%(token)s" data-url="/ai/chat/"><div id="cw-head"><span>&#10024; Ask Claude</span><span><select id="cw-lang" style="border:0;border-radius:6px;font-size:12px"><option value="ml-IN">Malayalam</option><option value="en-IN">English</option></select> <button id="cw-x" type="button" aria-label="Close">&times;</button></span></div>
<div id="cw-log"><div class="cw-m cw-a">Hello! Ask me about your leads and tasks, ask for a follow-up message, or say a new lead (name, phone, place, who gets it).</div><div id="cw-chips"><button type="button">Which leads need follow-up today?</button><button type="button">My overdue tasks</button><button type="button">Hot leads with no site visit</button></div></div>
<div id="cw-row"><input id="cw-in" placeholder="Type or speak..." autocomplete="off"><button id="cw-mic" type="button" aria-label="Speak">&#127908;</button><button id="cw-send" type="button">Send</button></div></div>"""

_JS = """<script>
(function () {
  var btn = document.getElementById("cw-btn"), box = document.getElementById("cw-box"); if (!btn || !box) { return; }
  var log = document.getElementById("cw-log"), inp = document.getElementById("cw-in"), send = document.getElementById("cw-send"), mic = document.getElementById("cw-mic"), lang = document.getElementById("cw-lang");
  var hist = [], busy = false;
  function phone() { return window.matchMedia && window.matchMedia("(max-width:640px)").matches; }
  function fit() { if (phone() && window.visualViewport && box.classList.contains("on")) { box.style.height = window.visualViewport.height + "px"; box.style.top = window.visualViewport.offsetTop + "px"; box.style.bottom = "auto"; } else { box.style.height = ""; box.style.top = ""; box.style.bottom = ""; } }
  if (window.visualViewport) { window.visualViewport.addEventListener("resize", fit); window.visualViewport.addEventListener("scroll", fit); }
  function openBox(on) {
    box.classList.toggle("on", on);
    if (phone()) { btn.style.display = on ? "none" : ""; document.documentElement.style.overflow = on ? "hidden" : ""; }
    fit(); if (on) { setTimeout(function () { log.scrollTop = log.scrollHeight; }, 50); }
  }
  btn.onclick = function () { openBox(true); if (!phone()) { inp.focus(); } };
  document.getElementById("cw-x").onclick = function () { openBox(false); };
  function add(text, cls, url) {
    var d = document.createElement("div"); d.className = "cw-m " + cls; d.textContent = text;
    if (url) { var a = document.createElement("a"); a.className = "cw-go"; a.href = url; a.textContent = "Open the lead form, already filled in"; d.appendChild(a); }
    log.appendChild(d); log.scrollTop = log.scrollHeight; return d;
  }
  function go() {
    var t = inp.value.trim(); if (!t || busy) { return; }
    busy = true; inp.value = ""; add(t, "cw-u"); hist.push({ role: "user", content: t });
    var ch = document.getElementById("cw-chips"); if (ch) { ch.remove(); }
    var wait = add("", "cw-a"); wait.innerHTML = '<span class="cw-dots"><span></span><span></span><span></span></span>';
    fetch(box.dataset.url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": box.dataset.token }, body: JSON.stringify({ messages: hist.slice(-8) }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        busy = false; log.removeChild(wait);
        if (d.error) { add(d.error, "cw-e"); hist.pop(); return; }
        add(d.reply, "cw-a", d.lead_url); hist.push({ role: "assistant", content: d.reply });
      })
      .catch(function () { busy = false; log.removeChild(wait); add("Could not reach the portal. Try again.", "cw-e"); hist.pop(); });
  }
  var chips = document.querySelectorAll("#cw-chips button"); for (var i = 0; i < chips.length; i++) { chips[i].onclick = function () { inp.value = this.textContent; go(); }; }
  send.onclick = go; inp.onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); go(); } };
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition, rec = null, on = false;
  if (!SR) { mic.style.display = "none"; }
  mic.onclick = function () {
    if (on && rec) { rec.stop(); return; }
    rec = new SR(); rec.lang = lang.value; rec.interimResults = false; rec.continuous = false;
    rec.onresult = function (e) { var t = ""; for (var i = e.resultIndex; i < e.results.length; i++) { t += e.results[i][0].transcript; } inp.value = (inp.value ? inp.value + " " : "") + t.trim(); };
    rec.onend = function () { on = false; mic.innerHTML = "&#127908;"; };
    rec.onerror = function () { on = false; mic.innerHTML = "&#127908;"; };
    rec.start(); on = true; mic.innerHTML = "&#9209;";
  };
})();
</script>"""


def widget(request):
    return _CSS + (_HTML % {"token": get_token(request)}) + _JS
