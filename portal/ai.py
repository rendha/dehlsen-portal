"""Claude inside the portal.  One small function, no extra library: it calls the Anthropic API with the standard library.

Settings (Render > Environment, on the web service):
    ANTHROPIC_API_KEY   the key from console.anthropic.com  (without it every AI feature simply says "not switched on")
    CLAUDE_MODEL        optional, default claude-haiku-5-5 (cheapest).  To upgrade later, set it to claude-sonnet-5-5 - nothing else changes.
Put a monthly spend limit in the Anthropic console so a mistake can never run up a bill."""
import base64
import json
import logging
import os
import urllib.error
import urllib.request

API = "https://api.anthropic.com/v1/messages"
log = logging.getLogger(__name__)


def configured():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def model():
    return os.environ.get("CLAUDE_MODEL", "").strip() or "claude-haiku-5-5"


def _call(key, system, user_content, max_tokens, timeout):
    body = json.dumps({"model": model(), "max_tokens": max_tokens, "system": system, "thinking": {"type": "disabled"},     # short answers: no thinking, or it uses up max_tokens before any text
                       "messages": [{"role": "user", "content": user_content}]}).encode("utf-8")
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def ask(system, user, max_tokens=500, timeout=40, images=None):
    """-> (text, error).  Exactly one of them is empty.  Never raises, so a page can always open.
    images = [(media_type, raw_bytes), ...] when Claude has to look at a photo."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return "", "Dehlsen Bot is not switched on yet."
    content = user
    if images:
        content = [{"type": "image", "source": {"type": "base64", "media_type": mt, "data": base64.b64encode(raw).decode("ascii")}} for mt, raw in images]
        content.append({"type": "text", "text": user})
    data = {}
    for attempt in (1, 2):                      # a second try with more room if the first answer was cut off before any text
        try:
            data = _call(key, system, content, max_tokens * (1 if attempt == 1 else 4), timeout)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = json.load(e).get("error", {}).get("message", "")
            except Exception:
                pass
            log.warning("Claude API HTTP %s %s", e.code, detail)
            return "", "Dehlsen Bot could not answer just now (error %s). Please try again." % e.code
        except Exception as e:                  # no network, timeout ...
            log.warning("Claude API failed: %s", e)
            return "", "Could not reach Dehlsen Bot just now."
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
        if text:
            return text, ""
        log.warning("Claude sent no text: stop_reason=%s blocks=%s", data.get("stop_reason"), [b.get("type") for b in data.get("content", [])])
        if data.get("stop_reason") != "max_tokens":
            break
    return "", "Dehlsen Bot gave an empty answer. Please try again."


def ask_json(system, user, max_tokens=600, timeout=40, images=None, plain_ok=False):
    """-> (dict, error).  Claude is told to answer with JSON only; this finds the JSON in whatever comes back."""
    text, error = ask(system, user, max_tokens=max_tokens, timeout=timeout, images=images)
    if error:
        return {}, error
    try:
        return json.loads(text[text.index("{"):text.rindex("}") + 1]), ""
    except Exception:
        if plain_ok and text.strip():                 # cut-off or plain answer: show the reply text, never raw JSON
            import re
            m = re.search(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)', text, re.S)
            if m:
                try:
                    return {"reply": json.loads('"' + m.group(1) + '"')}, ""
                except Exception:
                    return {"reply": m.group(1).replace('\\n', "\n").replace('\\"', '"')}, ""
            return {"reply": text.strip()}, ""
        log.warning("Claude answer was not JSON: %r", text[:300])
        return {}, "The answer could not be read. Please try again."
