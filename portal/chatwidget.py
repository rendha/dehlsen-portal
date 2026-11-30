"""The round chat button (bottom right of every page) and its small chat window.  Put on the page by middleware.py, only when Claude is switched on
(ANTHROPIC_API_KEY is set) and only for a logged-in person.  What the chat can see is decided on the server (ai_views.chat), not here."""
from django.middleware.csrf import get_token

_CSS = """<style>
#cw-btn{position:fixed;right:14px;bottom:14px;z-index:2147482999;width:52px;height:52px;border-radius:50%;border:0;background:#7b4fd1;color:#fff;font-size:24px;cursor:pointer;box-shadow:0 3px 12px rgba(0,0,0,.3)}
#cw-box{position:fixed;right:14px;bottom:76px;z-index:2147482999;width:min(360px,calc(100vw - 28px));height:min(70vh,520px);background:#fff;border-radius:16px;box-shadow:0 8px 32px rgba(0,0,0,.28);display:none;flex-direction:column;overflow:hidden;font:14px/1.45 system-ui,sans-serif;color:#1d2733}
#cw-box.on{display:flex}
#cw-head{background:#7b4fd1;color:#fff;padding:10px 12px;font-weight:700;display:flex;justify-content:space-between;align-items:center}
#cw-head button{background:none;border:0;color:#fff;font-size:18px;cursor:pointer}
#cw-log{flex:1;overflow:auto;padding:10px;background:#f4f7fb}
.cw-m{max-width:88%;padding:8px 10px;border-radius:12px;margin:0 0 8px;white-space:pre-wrap;word-wrap:break-word}
.cw-u{background:#dcf8c6;margin-left:auto}.cw-a{background:#fff;border:1px solid #e3e9f1}.cw-e{background:#fde8e8;color:#b02f2f}
.cw-a a.cw-go{display:block;margin-top:8px;text-align:center;background:#2e9e5b;color:#fff;border-radius:9px;padding:8px;text-decoration:none;font-weight:700}
#cw-row{display:flex;gap:6px;padding:8px;border-top:1px solid #e3e9f1;background:#fff}
#cw-in{flex:1;border:1px solid #e3e9f1;border-radius:10px;padding:8px;font:inherit;min-width:0}
#cw-row button{border:0;border-radius:10px;padding:0 11px;font-size:16px;cursor:pointer;background:#eef3fa;color:#3B73B9}
#cw-send{background:#3B73B9!important;color:#fff!important}
@media print{#cw-btn,#cw-box{display:none!important}}
</style>"""

_HTML = """<button id="cw-btn" type="button" title="Ask Claude" aria-label="Ask Claude">&#10024;</button>
<div id="cw-box" data-token="%(token)s" data-url="/ai/chat/"><div id="cw-head"><span>&#10024; Ask Claude</span><span><select id="cw-lang" style="border:0;border-radius:6px;font-size:12px"><option value="ml-IN">Malayalam</option><option value="en-IN">English</option></select> <button id="cw-x" type="button" aria-label="Close">&times;</button></span></div>
<div id="cw-log"><div class="cw-m cw-a">Hello! Ask me about your leads and tasks, ask for a follow-up message, or say a new lead (name, phone, place, who gets it).</div></div>
<div id="cw-row"><input id="cw-in" placeholder="Type or press the microphone" autocomplete="off"><button id="cw-mic" type="button" aria-label="Speak">&#127908;</button><button id="cw-send" type="button">Send</button></div></div>"""

_JS = """<script>
(function () {
  var btn = document.getElementById("cw-btn"), box = document.getElementById("cw-box"); if (!btn || !box) { return; }
  var log = document.getElementById("cw-log"), inp = document.getElementById("cw-in"), send = document.getElementById("cw-send"), mic = document.getElementById("cw-mic"), lang = document.getElementById("cw-lang");
  var hist = [], busy = false;
  btn.onclick = function () { box.classList.toggle("on"); if (box.classList.contains("on")) { inp.focus(); } };
  document.getElementById("cw-x").onclick = function () { box.classList.remove("on"); };
  function add(text, cls, url) {
    var d = document.createElement("div"); d.className = "cw-m " + cls; d.textContent = text;
    if (url) { var a = document.createElement("a"); a.className = "cw-go"; a.href = url; a.textContent = "Open the lead form, already filled in"; d.appendChild(a); }
    log.appendChild(d); log.scrollTop = log.scrollHeight; return d;
  }
  function go() {
    var t = inp.value.trim(); if (!t || busy) { return; }
    busy = true; inp.value = ""; add(t, "cw-u"); hist.push({ role: "user", content: t });
    var wait = add("...", "cw-a");
    fetch(box.dataset.url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": box.dataset.token }, body: JSON.stringify({ messages: hist.slice(-8) }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        busy = false; log.removeChild(wait);
        if (d.error) { add(d.error, "cw-e"); hist.pop(); return; }
        add(d.reply, "cw-a", d.lead_url); hist.push({ role: "assistant", content: d.reply });
      })
      .catch(function () { busy = false; log.removeChild(wait); add("Could not reach the portal. Try again.", "cw-e"); hist.pop(); });
  }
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
