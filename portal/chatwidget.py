"""The round chat button (bottom right of every page) and its small chat window.  Put on the page by middleware.py, only when Claude is switched on
(ANTHROPIC_API_KEY is set) and only for a logged-in person.  What the chat can see is decided on the server (ai_views.chat), not here."""
from django.middleware.csrf import get_token

_CSS = """<style>
#cw-btn{position:fixed;right:12px;bottom:90px;z-index:2147482999;width:48px;height:48px;padding:0;border-radius:50%;border:2px solid #fff;background:#3B73B9;cursor:pointer;box-shadow:0 3px 10px rgba(0,0,0,.28);display:flex;align-items:center;justify-content:center;overflow:hidden}
#cw-btn svg{display:block}
#cw-lab{position:fixed;right:12px;bottom:70px;z-index:2147482998;font:700 10px/1 system-ui,sans-serif;color:#3B73B9;background:#fff;border-radius:8px;padding:2px 6px;box-shadow:0 1px 4px rgba(0,0,0,.18);pointer-events:none;width:auto}
#cw-box{position:fixed;right:14px;bottom:140px;z-index:2147482999;width:min(360px,calc(100vw - 28px));height:min(65vh,520px);background:#fff;border-radius:20px;box-shadow:0 12px 40px rgba(0,0,0,.3);display:none;flex-direction:column;overflow:hidden;font:14px/1.45 system-ui,sans-serif;color:#1d2733}
#cw-box.on{display:flex}
#cw-head{background:#3B73B9;color:#fff;border-bottom:3px solid #dbe9f6;padding:12px 14px;font-weight:700;display:flex;justify-content:space-between;align-items:center}
#cw-head button{background:none;border:0;color:#fff;font-size:18px;cursor:pointer}
#cw-head{gap:8px;flex-wrap:nowrap}
#cw-head>span:first-child{white-space:nowrap;min-width:0;overflow:hidden;text-overflow:ellipsis}
.cw-r{display:flex;align-items:center;gap:6px;flex-shrink:0}
#cw-lang{max-width:96px}
#cw-log{flex:1;overflow:auto;padding:10px;background:#f4f7fb}
.cw-m{max-width:88%;padding:9px 12px;border-radius:16px;margin:0 0 9px;white-space:pre-wrap;word-wrap:break-word;line-height:1.5}
#cw-chips{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 10px}
#cw-chips button{border:1px solid #b9cde8;background:#fff;color:#3B73B9;border-radius:16px;padding:6px 11px;font:inherit;font-size:13px;cursor:pointer}
.cw-dots span{display:inline-block;width:7px;height:7px;margin:0 2px;border-radius:50%;background:#3B73B9;animation:cwb 1s infinite}.cw-dots span:nth-child(2){animation-delay:.15s}.cw-dots span:nth-child(3){animation-delay:.3s}
@keyframes cwb{0%,80%,100%{opacity:.25}40%{opacity:1}}
.cw-u{background:#3B73B9;color:#fff;margin-left:auto;border-bottom-right-radius:4px}.cw-a{background:#fff;border:1px solid #e3e9f1;border-bottom-left-radius:4px}.cw-e{background:#fde8e8;color:#b02f2f}
.cw-a a.cw-go{display:block;margin-top:8px;text-align:center;background:#2e9e5b;color:#fff;border-radius:9px;padding:8px;text-decoration:none;font-weight:700}
#cw-row{display:flex;gap:6px;padding:8px;border-top:1px solid #e3e9f1;background:#fff}
#cw-in{flex:1;border:1px solid #e3e9f1;border-radius:10px;padding:8px;font:inherit;min-width:0}
#cw-row button{border:0;border-radius:10px;padding:0 11px;font-size:16px;cursor:pointer;background:#eef3fa;color:#3B73B9}
#cw-send{background:#3B73B9!important;color:#fff!important;font-weight:700}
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
#cw-btn{right:10px;bottom:96px}
#cw-lab{right:10px;bottom:76px}
}
@media print{#cw-btn,#cw-box{display:none!important}}
</style>"""

_HTML = """<button id="cw-btn" type="button" title="Dehlsen Bot" aria-label="Dehlsen Bot"><svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true"><circle cx="24" cy="24" r="24" fill="#3B73B9"/><g stroke="#dbe9f6" stroke-width="2.4" stroke-linecap="round"><line x1="39.0" y1="24.0" x2="44.0" y2="24.0"/><line x1="37.0" y1="31.5" x2="41.3" y2="34.0"/><line x1="31.5" y1="37.0" x2="34.0" y2="41.3"/><line x1="24.0" y1="39.0" x2="24.0" y2="44.0"/><line x1="16.5" y1="37.0" x2="14.0" y2="41.3"/><line x1="11.0" y1="31.5" x2="6.7" y2="34.0"/><line x1="9.0" y1="24.0" x2="4.0" y2="24.0"/><line x1="11.0" y1="16.5" x2="6.7" y2="14.0"/><line x1="16.5" y1="11.0" x2="14.0" y2="6.7"/><line x1="24.0" y1="9.0" x2="24.0" y2="4.0"/><line x1="31.5" y1="11.0" x2="34.0" y2="6.7"/><line x1="37.0" y1="16.5" x2="41.3" y2="14.0"/></g><circle cx="24" cy="24" r="12.5" fill="#ffffff"/><polygon points="26,13 17,27 23,27 21,36 31,21 25,21" fill="#3B73B9"/></svg></button><span id="cw-lab">Dehlsen Bot</span>
<div id="cw-box" data-token="%(token)s" data-url="/ai/chat/"><div id="cw-head"><span style="display:flex;align-items:center;gap:8px"><svg viewBox="0 0 48 48" width="30" height="30" aria-hidden="true"><circle cx="24" cy="24" r="24" fill="#ffffff"/><g stroke="#3B73B9" stroke-width="2.4" stroke-linecap="round"><line x1="39.0" y1="24.0" x2="44.0" y2="24.0"/><line x1="37.0" y1="31.5" x2="41.3" y2="34.0"/><line x1="31.5" y1="37.0" x2="34.0" y2="41.3"/><line x1="24.0" y1="39.0" x2="24.0" y2="44.0"/><line x1="16.5" y1="37.0" x2="14.0" y2="41.3"/><line x1="11.0" y1="31.5" x2="6.7" y2="34.0"/><line x1="9.0" y1="24.0" x2="4.0" y2="24.0"/><line x1="11.0" y1="16.5" x2="6.7" y2="14.0"/><line x1="16.5" y1="11.0" x2="14.0" y2="6.7"/><line x1="24.0" y1="9.0" x2="24.0" y2="4.0"/><line x1="31.5" y1="11.0" x2="34.0" y2="6.7"/><line x1="37.0" y1="16.5" x2="41.3" y2="14.0"/></g><circle cx="24" cy="24" r="12.5" fill="#3B73B9"/><polygon points="26,13 17,27 23,27 21,36 31,21 25,21" fill="#ffffff"/></svg><b>Dehlsen Bot</b></span><span class="cw-r"><select id="cw-lang" style="border:0;border-radius:6px;font-size:12px"><option value="ml-IN">Malayalam</option><option value="en-IN">English</option></select> <button id="cw-x" type="button" aria-label="Close">&times;</button></span></div>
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
    if (phone()) { btn.style.display = on ? "none" : ""; var lab = document.getElementById("cw-lab"); if (lab) { lab.style.display = on ? "none" : ""; } document.documentElement.style.overflow = on ? "hidden" : ""; }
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
    var t = inp.value.trim().replace(/([0-9]+(?:[.][0-9]+)?) *(?:kgs?|kilograms?)(?![a-z])/gi, "$1 kW"); if (!t || busy) { return; }   // phone dictation hears "kilowatt" as "kg"
    busy = true; inp.value = ""; add(t, "cw-u"); hist.push({ role: "user", content: t });
    var ch = document.getElementById("cw-chips"); if (ch) { ch.remove(); }
    var wait = add("", "cw-a"); wait.innerHTML = '<span class="cw-dots"><span></span><span></span><span></span></span>';
    fetch(box.dataset.url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": box.dataset.token }, body: JSON.stringify({ messages: hist.slice(-8) }) })
      .then(function (r) { if (!r.ok && r.status !== 200) { var e = new Error("http"); e.status = r.status; throw e; } return r.json(); })
      .then(function (d) {
        busy = false; log.removeChild(wait);
        if (d.error) { add(d.error, "cw-e"); hist.pop(); return; }
        add(d.reply, "cw-a", d.lead_url); hist.push({ role: "assistant", content: d.reply });
      })
      .catch(function (err) { busy = false; log.removeChild(wait); add((err && err.status ? "The portal answered with error " + err.status + ". " : "Could not reach the portal. ") + (err && err.status === 403 ? "Please refresh the page and try again." : "Try again."), "cw-e"); hist.pop(); });
  }
  var chips = document.querySelectorAll("#cw-chips button"); for (var i = 0; i < chips.length; i++) { chips[i].onclick = function () { inp.value = this.textContent; go(); }; }
  send.onclick = go; inp.onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); go(); } };
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition, rec = null, on = false, heard = false;
  function note(t) { var d = document.createElement("div"); d.className = "cw-m cw-a"; d.textContent = t; log.appendChild(d); log.scrollTop = log.scrollHeight; }
  function off() { on = false; mic.innerHTML = "&#127908;"; mic.style.background = ""; }
  mic.onclick = function () {
    if (/iPhone|iPad|iPod/.test(navigator.userAgent)) { inp.focus(); note("On iPhone, tap the microphone key at the bottom right of your keyboard and speak. It types into the box for you. (If you do not see that key: Settings > General > Keyboard > turn on Enable Dictation.)"); return; }
    if (!SR) { note("Voice typing is not supported in this browser. Tap the text box and use the microphone key on your phone keyboard instead."); return; }
    if (on && rec) { rec.stop(); return; }
    try {
      rec = new SR(); rec.lang = lang.value; rec.interimResults = false; rec.continuous = false; heard = false;
      rec.onresult = function (e) { heard = true; var t = ""; for (var i = e.resultIndex; i < e.results.length; i++) { t += e.results[i][0].transcript; } inp.value = (inp.value ? inp.value + " " : "") + t.trim(); inp.focus(); };
      rec.onend = function () { off(); if (!heard && !rec.__err) { note("I did not hear anything. Tap the mic and speak again."); } };
      rec.onerror = function (e) {
        rec.__err = true; off(); var c = e && e.error;
        if (c === "not-allowed" || c === "service-not-allowed") { note("Microphone is blocked. Allow the microphone for this site in your phone browser settings (lock icon next to the address), then try again."); }
        else if (c === "language-not-supported") { note("This phone cannot recognise " + lang.options[lang.selectedIndex].text + " voice. Choose English, or use the microphone key on your keyboard."); }
        else if (c === "network") { note("Voice needs an internet connection. Check your network and try again."); }
        else if (c === "no-speech") { note("I did not hear anything. Tap the mic and speak again."); }
        else if (c !== "aborted") { note("Voice typing did not work (" + c + "). You can use the microphone key on your phone keyboard instead."); }
      };
      rec.start(); on = true; mic.innerHTML = "&#9209;"; mic.style.background = "#fde2e2";
    } catch (err) { off(); note("Could not start the microphone. Use the microphone key on your phone keyboard instead."); }
  };
})();
</script>"""


def widget(request):
    return _CSS + (_HTML % {"token": get_token(request)}) + _JS
