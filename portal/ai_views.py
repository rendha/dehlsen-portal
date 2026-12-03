"""The Claude helpers that staff use: speak / type a lead, draft a follow-up message, read an electricity bill photo, and (directors) ask the portal.
Claude only drafts, reads and fills in: every result is shown to a person who checks it.  Nothing is saved or sent by Claude itself."""
import io
import json
import re
import urllib.parse

from django.contrib.auth import get_user_model
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

import logging

from . import ai, ai_summary, company_ai
from .models import Lead, SitePhoto
from . import views

log = logging.getLogger(__name__)

User = get_user_model()


def _body(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return {}


# ---------------------------------------------------------------- speak or type a lead
LEAD_SYSTEM = """You fill in a lead form for Dehlsen Energy, a solar installer in Kerala, India.
The person speaks or types in Malayalam, English or a mix (Manglish). Return ONLY a JSON object, nothing else, with exactly these keys:
customer_name (English letters), phone (digits only, as spoken; empty if not said), area (place, English letters), need_choice (one of: call, visit, "call,visit", other),
other_text (only if need_choice is other), priority (hot, medium or cold; empty if not said), customer_type (residential, commercial, industrial, or empty),
dcr_choice (dcr, non_dcr, undecided, or empty; only for residential), system_type (on_grid, off_grid, hybrid, other, or empty), system_other (empty unless other),
assigned_to_name (the person who should get the lead, exactly as in the list of people given, or empty), bank_loan (true or false), note (anything else useful, short; include the kW size if said),
question (ONE short question in the same language the person used, asking for the most important thing still missing among: customer name, phone number, who gets the lead; empty if those three are known).
Never invent a value. If it was not said, leave it empty."""


@require_POST
def lead_parse(request):
    text = str(_body(request).get("text", "")).strip()[:2000]
    if not text:
        return JsonResponse({"error": "Say or type something first."})
    people = [u for u in User.objects.filter(is_active=True).order_by("first_name", "username")]
    names = ", ".join(views._person(u) for u in people)
    data, error = ai.ask_json(LEAD_SYSTEM, "People who can get a lead: %s\n\nWhat was said:\n%s" % (names, text), max_tokens=500)
    if error:
        return JsonResponse({"error": error})
    want = (str(data.get("assigned_to_name") or "")).strip().lower()
    pid = ""
    if want:
        for u in people:
            hay = {views._person(u).lower(), (u.first_name or "").lower(), (u.username or "").lower()}
            if want in hay or any(want and h and (want in h or h in want) for h in hay):
                pid = str(u.id)
                break
    phone = re.sub(r"[^0-9+]", "", str(data.get("phone") or ""))
    out = {
        "customer_name": str(data.get("customer_name") or "").strip(), "phone": phone, "area": str(data.get("area") or "").strip(),
        "need_choice": data.get("need_choice") if data.get("need_choice") in ("call", "visit", "call,visit", "other") else "",
        "other_text": str(data.get("other_text") or "").strip(),
        "priority": data.get("priority") if data.get("priority") in ("hot", "medium", "cold") else "",
        "customer_type": data.get("customer_type") if data.get("customer_type") in ("residential", "commercial", "industrial") else "",
        "dcr_choice": data.get("dcr_choice") if data.get("dcr_choice") in ("dcr", "non_dcr", "undecided") else "",
        "system_type": data.get("system_type") if data.get("system_type") in ("on_grid", "off_grid", "hybrid", "other") else "",
        "system_other": str(data.get("system_other") or "").strip(), "assigned_to": pid, "bank_loan": bool(data.get("bank_loan")),
        "note": str(data.get("note") or "").strip()[:500],
    }
    question = str(data.get("question") or "").strip()
    if not out["customer_name"] and not question:
        question = "Whose lead is this? Please say the customer's name."
    if want and not pid:
        question = question or "I could not find %s in the people list. Who should get this lead?" % data.get("assigned_to_name")
    return JsonResponse({"fields": out, "question": question})


# ---------------------------------------------------------------- follow-up message
FOLLOW_SYSTEM = """You write short WhatsApp follow-up messages for a salesperson at Dehlsen Energy, a solar installer in Kerala, India.
Write ONLY the message text, nothing else. 2 to 4 short lines, warm and respectful, use the customer's first name, mention what was last done only if the history says so,
no prices or discounts unless they are in the facts, and end with one simple next step or question (a site visit, the quotation, or a good time to call).
Sign off with: Dehlsen Energy. Language: %s."""


@require_POST
def lead_followup(request, pk):
    lead = get_object_or_404(Lead.objects.select_related("assigned_to", "entered_by").prefetch_related("events__by"), pk=pk)
    if not views._may_touch(request.user, lead):
        return JsonResponse({"error": "This lead is not yours."})
    ml = _body(request).get("lang") == "ml"
    views._attach_stages([lead])
    facts = ["Customer: %s" % lead.customer_name, "Place: %s" % (lead.area or "not known"), "Stage: %s" % lead.stage_label,
             "Wanted: %s" % ", ".join(lead.need_list), "Salesperson writing: %s" % views._person(request.user)]
    if lead.note:
        facts.append("Note: %s" % lead.note[:300])
    if lead.quote:
        facts.append("A quotation %s was given on %s." % (lead.quote.get("offer_no") or "", lead.quote["date"]))
    events = list(lead.events.all())[-8:]
    if events:
        facts.append("History (oldest first):")
        facts += ["- %s: %s" % (e.created_at.strftime("%d %b"), e.text) for e in events]
    text, error = ai.ask(FOLLOW_SYSTEM % ("Malayalam, written in Malayalam script" if ml else "English"), "\n".join(facts), max_tokens=300)
    if error:
        return JsonResponse({"error": error})
    digits = re.sub(r"\D", "", lead.phone or "")
    if len(digits) == 10:
        digits = "91" + digits
    wa = ("https://wa.me/%s?text=%s" % (digits, urllib.parse.quote(text))) if digits else ""
    return JsonResponse({"text": text, "wa": wa})


# ---------------------------------------------------------------- electricity bill photo
BILL_SYSTEM = """You read a photo of a Kerala electricity (KSEB) bill, in Malayalam and/or English. Return ONLY a JSON object with exactly these keys:
readable (true if you can read the bill, false if the photo is too blurry or is not a bill), consumer_number, name, address, tariff, connected_load_kw, phase, units_this_bill,
billing_period, bill_date, due_date, amount_due.
Copy values exactly as printed (names and addresses in English letters). Use null for anything you cannot read. Never guess a number."""
BILL_LABELS = [("consumer_number", "Consumer number"), ("name", "Name"), ("address", "Address"), ("tariff", "Tariff"), ("connected_load_kw", "Connected load (kW)"),
               ("phase", "Phase"), ("units_this_bill", "Units this bill"), ("billing_period", "Billing period"), ("bill_date", "Bill date"),
               ("due_date", "Due date"), ("amount_due", "Amount due")]


def _prep_image(raw):
    """Shrink the photo (cheaper and faster for Claude) and return it as a JPEG."""
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((1600, 1600))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return "image/jpeg", out.getvalue()


@require_POST
def lead_bill(request, pk):
    lead = get_object_or_404(Lead, pk=pk)
    if not views._may_touch(request.user, lead):
        return JsonResponse({"error": "This lead is not yours."})
    photo = SitePhoto.objects.filter(lead=lead, caption=views.BILL).order_by("-id").first()
    if photo is None:
        return JsonResponse({"error": "There is no electricity bill photo on this lead yet. Add one and save first."})
    try:
        image = _prep_image(bytes(photo.data))
    except Exception:
        return JsonResponse({"error": "The photo could not be opened."})
    data, error = ai.ask_json(BILL_SYSTEM, "Read this electricity bill.", max_tokens=500, images=[image])
    if error:
        return JsonResponse({"error": error})
    if data.get("readable") is False:
        return JsonResponse({"error": "The bill is not clear enough to read. Take the photo again, flat and in good light."})
    rows = [{"label": label, "value": str(data.get(key))} for key, label in BILL_LABELS if data.get(key) not in (None, "", "null")]
    if not rows:
        return JsonResponse({"error": "Nothing could be read from this photo."})
    return JsonResponse({"consumer_number": str(data.get("consumer_number") or "").strip(), "rows": rows, "note": "Bill: " + "; ".join("%s %s" % (r["label"], r["value"]) for r in rows)[:290]})


# ---------------------------------------------------------------- directors: ask the portal
ASK_SYSTEM = """You answer questions for the directors of Dehlsen Energy, a solar installer in Kerala, about their sales leads and tasks.
Use ONLY the data given. If the data cannot answer the question, say so plainly. Never invent a name or a number; count carefully.
Answer in short plain English (Malayalam if the question is in Malayalam), at most 150 words. When you name leads, give the customer name and who has it."""


def ask_portal(request):
    if not (views._is_director(request.user) or views._is_lead_head(request.user)):
        return redirect("home")
    question = (request.POST.get("q", "") if request.method == "POST" else "").strip()[:500]
    answer = error = ""
    if question:
        data_text, system = ai_summary.leads_snapshot(), ASK_SYSTEM
        if company_ai.allowed(request.user):
            try:
                data_text += "\n\nCompany data (money, projects, trends):\n" + company_ai.snapshot()
                system += "\n" + company_ai.COMPANY_RULES
            except Exception:
                log.exception("company data for the bot failed")
        answer, error = ai.ask(system, "Data from the portal:\n%s\n\nQuestion: %s" % (data_text, question), max_tokens=700, timeout=60)
    return render(request, "portal/ask.html", {"q": question, "answer": answer, "error": error, "model": ai.model()})


# ---------------------------------------------------------------- the chat button (every page, every logged-in person)
CHAT_SYSTEM = """You are Dehlsen Bot, the assistant inside the Dehlsen Energy portal (a solar installer in Kerala, India). If asked who or what you are, say you are Dehlsen Bot, the company's portal assistant; never mention any AI company or model name. You are talking to %(who)s, who may see: %(scope)s.
You are given the portal data this person is allowed to see. Use ONLY that data: never invent a name, number, date or reason, and say so plainly when the data cannot answer. If asked about anything outside it (other people's leads, money, accounts), say you cannot see that.
Reply in the language the person writes in (Malayalam, English or a mix). Keep it short and plain. Counting must be careful.
You can also: write a WhatsApp follow-up message (2 to 4 short lines, warm, no prices) when asked; and help create a lead.
To help create a lead, put the details you were given in "new_lead" so the portal can open the Add lead form filled in; the person checks and saves it. Never say the lead is saved.
Return ONLY a JSON object: {"reply": "your answer as plain text", "new_lead": null or {"customer_name": "", "phone": "digits only", "area": "", "priority": "hot|medium|cold or empty", "need_choice": "call|visit|call,visit or empty", "assigned_to_name": "a person from the people list or empty", "campaign_name": "only if the person says the lead came from a campaign, else empty", "note": ""}}
If a new lead is wanted but the customer's name is missing, ask for it in "reply" and set new_lead to null."""

CHAT_LIMIT_PER_DAY = 60
_CHAT_COUNT = {}


@require_POST
def chat(request):
    try:
        return _chat(request)
    except Exception as exc:                 # never send the phone an HTML error page: say what went wrong, and log it for Render
        import logging
        logging.getLogger(__name__).exception("Dehlsen Bot chat failed")
        return JsonResponse({"error": "The bot hit a problem (%s). Please tell the office." % type(exc).__name__})


def _chat(request):
    from django.utils import timezone
    from . import viewmode
    day = timezone.localdate()
    key = (request.user.id, day)
    _CHAT_COUNT.clear() if len(_CHAT_COUNT) > 500 else None
    if _CHAT_COUNT.get(key, 0) >= CHAT_LIMIT_PER_DAY:
        return JsonResponse({"error": "That is enough chat for today. Please try again tomorrow."})
    msgs = []
    for m in (_body(request).get("messages") or [])[-8:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and str(m.get("content", "")).strip():
            msgs.append("%s: %s" % ("Person" if m["role"] == "user" else "Assistant", str(m["content"]).strip()[:600]))
    if not msgs or not msgs[-1].startswith("Person:"):
        return JsonResponse({"error": "Type or say something first."})
    see_all = ((views._is_director(request.user) or views._is_lead_head(request.user)) and not viewmode.mine_mode(request)) or company_ai.allowed(request.user)     # the five company people ask about everything, whatever view they are in
    people = ", ".join(views._person(u) for u in User.objects.filter(is_active=True).order_by("first_name", "username"))
    system = CHAT_SYSTEM % {"who": views._person(request.user), "scope": "every lead and task in the company" if see_all else "only the leads he entered or was given, and only his own tasks"}
    data_text = ai_summary.leads_snapshot(user=request.user, own_only=not see_all)
    if see_all and company_ai.allowed(request.user):             # admin, Imran, Rijul, Fousan, Siraj: also the money, projects and trends of the whole company
        try:
            data_text += "\n\nCompany data (money, projects, trends):\n" + company_ai.snapshot()
            system += "\n" + company_ai.COMPANY_RULES
        except Exception:
            log.exception("company data for the bot failed")
    data, error = ai.ask_json(system, "People list: %s\n\nPortal data:\n%s\n\nConversation so far:\n%s" % (people, data_text, "\n".join(msgs)), max_tokens=1500, timeout=60, plain_ok=True)
    if error:
        return JsonResponse({"error": error})
    _CHAT_COUNT[key] = _CHAT_COUNT.get(key, 0) + 1
    out = {"reply": str(data.get("reply") or "").strip() or "I could not find an answer."}
    nl = data.get("new_lead")
    if isinstance(nl, dict) and str(nl.get("customer_name") or "").strip():
        want = str(nl.get("assigned_to_name") or "").strip().lower()
        pid = ""
        if want:
            for u in User.objects.filter(is_active=True):
                hay = {views._person(u).lower(), (u.first_name or "").lower(), (u.username or "").lower()}
                if want in hay or any(h and (want in h or h in want) for h in hay):
                    pid = str(u.id)
                    break
        params = {"customer_name": str(nl.get("customer_name")).strip()[:120], "phone": re.sub(r"[^0-9+]", "", str(nl.get("phone") or ""))[:20],
                  "area": str(nl.get("area") or "").strip()[:100], "campaign_name": str(nl.get("campaign_name") or "").strip()[:120], "note": str(nl.get("note") or "").strip()[:300], "assigned_to": pid}
        if nl.get("priority") in ("hot", "medium", "cold"):
            params["priority"] = nl["priority"]
        if nl.get("need_choice") in ("call", "visit", "call,visit"):
            params["need_choice"] = nl["need_choice"]
        out["lead_url"] = "/leads/add/?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
    return JsonResponse(out)
