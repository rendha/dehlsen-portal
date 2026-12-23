"""Link an existing (old) quotation to a lead, and make a lead from a quotation that has none.  Nothing here changes the lead's stage by itself."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import sales
from .models import Lead
from .views import _digits, _is_lead_head, _lead_log, _may_touch


def _quotations():
    from quotations.models import Quotation
    return Quotation


def _rows(qs, linked):
    """Shows each quotation with enough to tell them apart: number, time made, customer, size, system, DCR, inverter, place, price.
    A customer with several quotations (same phone) is told 'Quotation 2 of 3' and the newest is marked Latest."""
    Quotation = _quotations()
    qs = list(qs)
    order = {}
    for qid, phone in Quotation.objects.order_by("date", "id").values_list("id", "phone"):
        key = _digits(phone)
        if key:
            order.setdefault(key, []).append(qid)
    out = []
    for q in qs:
        key = _digits(q.phone)
        same = order.get(key, [])
        n = same.index(q.id) + 1 if q.id in same else 1
        out.append({"id": q.id, "offer": q.offer_no or ("#%s" % q.id), "name": q.business_name or q.customer_name, "contact": q.customer_name if q.business_name and q.customer_name and q.customer_name != q.business_name else "", "phone": q.phone, "date": q.date,
                    "made": getattr(q, "created_at", None), "kw": q.system_size, "price": sales.indian(q.final_quotation_price) if q.final_quotation_price else "",
                    "won": q.is_customer, "lead": linked.get(q.id), "system": q.get_system_type_display(), "dcr": q.get_panel_dcr_status_display(),
                    "inverter": q.inverter_make, "place": q.location, "nth": n, "of": len(same), "latest": len(same) > 1 and n == len(same),
                    "panel": _panel_text(q), "inv": _inverter_text(q), "pdf": _pdf_url(q)})
    return out


def _pdf_url(q):
    """The quotation's PDF in our own page (Back and Share buttons); the quotation page if that cannot be made."""
    try:
        from quotations.filenames import pdf_filename
        return reverse("quotation_pdf_view", args=[q.id, pdf_filename(q)])
    except Exception:
        return "/sales/quotation/%s/" % q.id


def _panel_text(q):
    """'Waaree 540W x 6' (and the second panel for a DCR + Non-DCR quotation)."""
    def one(opt, qty):
        if not opt:
            return ""
        w = format(opt.wattage.normalize(), "f") if opt.wattage is not None else ""
        return ("%s %sW x %s" % (opt.company, w, qty)).strip() if qty else ("%s %sW" % (opt.company, w)).strip()
    qty1 = q.panel_quantity_manual if q.panel_quantity_manual else q.panel_quantity
    parts = [one(q.panel_option, qty1)]
    if getattr(q, "panel2_option", None):
        parts.append(one(q.panel2_option, q.panel2_quantity))
    return " + ".join(p for p in parts if p)


def _inverter_text(q):
    return " ".join(x for x in (q.inverter_make, q.inverter_model) if x).strip()


def _linked_map():
    """quotation id -> the lead that already holds it."""
    return {l.quotation_id: l for l in Lead.objects.exclude(quotation_id__isnull=True)}


@login_required
def link(request, pk):
    """Pick an old quotation for this lead.  Same-phone ones come first."""
    lead = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, lead):
        messages.error(request, "Only the lead's owner or a lead head can link a quotation.")
        return redirect("leads")
    Quotation = _quotations()
    q = (request.GET.get("q") or "").strip()
    linked = _linked_map()
    mine = _digits(lead.phone)
    if q:
        d = _digits(q)
        flt = Q(customer_name__icontains=q) | Q(business_name__icontains=q) | Q(offer_no__icontains=q)
        if len(d) >= 4:
            flt |= Q(phone__icontains=d[-10:])
        qs = Quotation.objects.filter(flt)
    else:
        # this customer's own quotations: same phone, the same name, and the one already linked
        flt = Q(pk=lead.quotation_id) if lead.quotation_id else Q(pk__isnull=True)
        if mine:
            flt |= Q(phone__icontains=mine)
        if lead.customer_name:
            flt |= Q(customer_name__iexact=lead.customer_name) | Q(business_name__iexact=lead.customer_name)
        qs = Quotation.objects.filter(flt)
    rows = _rows(qs.order_by("-date", "-id")[:60], linked)
    for r in rows:
        r["same"] = bool(mine and _digits(r["phone"]) == mine)
        r["current"] = r["id"] == lead.quotation_id
    rows.sort(key=lambda r: (not r["current"], not r["same"], 0))   # the lead's own first, then same phone; date order kept
    return render(request, "portal/lead_link.html", {"lead": lead, "rows": rows, "q": q, "mode": "link"})


@login_required
@require_POST
def link_save(request, pk):
    lead = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, lead):
        messages.error(request, "Only the lead's owner or a lead head can link a quotation.")
        return redirect("leads")
    Quotation = _quotations()
    qid = request.POST.get("quotation", "")
    quote = Quotation.objects.filter(pk=qid).first() if qid.isdigit() else None
    if quote is None:
        messages.error(request, "That quotation was not found.")
        return redirect(reverse("lead_link", args=[lead.pk]))
    other = Lead.objects.filter(quotation_id=quote.pk).exclude(pk=lead.pk).first()
    if other is not None:
        messages.error(request, "That quotation already belongs to the lead of %s." % other.customer_name)
        return redirect(reverse("lead_link", args=[lead.pk]))
    lead.quotation_id = quote.pk
    lead.save(update_fields=["quotation_id"])
    _lead_log(lead, request.user, "quote", "linked quotation %s" % (quote.offer_no or quote.pk), alert=False)
    messages.success(request, "Quotation %s linked to %s." % (quote.offer_no or quote.pk, lead.customer_name))
    return redirect("leads")


@login_required
@require_POST
def delete_quotation(request, pk, qid):
    """Deletes one quotation from the customer's list.  Refused if it is a won customer or another lead holds it."""
    from django.db.models import ProtectedError
    lead = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, lead):
        messages.error(request, "Only the lead's owner or a lead head can delete a quotation.")
        return redirect("leads")
    Quotation = _quotations()
    quote = Quotation.objects.filter(pk=qid).first()
    back = redirect(reverse("lead_link", args=[lead.pk]))
    if quote is None:
        messages.error(request, "That quotation was not found.")
        return back
    if quote.is_customer:
        messages.error(request, "This quotation belongs to a customer who has already confirmed. It cannot be deleted here.")
        return back
    other = Lead.objects.filter(quotation_id=quote.pk).exclude(pk=lead.pk).first()
    if other is not None:
        messages.error(request, "This quotation belongs to the lead of %s, so it cannot be deleted from here." % other.customer_name)
        return back
    label = quote.offer_no or quote.pk
    try:
        quote.delete()
    except ProtectedError:
        messages.error(request, "Quotation %s is used elsewhere and cannot be deleted." % label)
        return back
    if lead.quotation_id == qid:
        lead.quotation_id = None
        lead.save(update_fields=["quotation_id"])
    _lead_log(lead, request.user, "note", "deleted quotation %s" % label, alert=False)
    messages.success(request, "Quotation %s deleted." % label)
    return back


@login_required
@require_POST
def unlink(request, pk):
    lead = get_object_or_404(Lead, pk=pk)
    if not _may_touch(request.user, lead):
        messages.error(request, "Only the lead's owner or a lead head can do this.")
        return redirect("leads")
    old = lead.quotation_id
    lead.quotation_id = None
    lead.save(update_fields=["quotation_id"])
    _lead_log(lead, request.user, "note", "unlinked quotation #%s" % old, alert=False)
    messages.success(request, "Quotation unlinked.")
    return redirect("leads")


@login_required
def unlinked(request):
    """Quotations that no lead holds (by link or by phone).  Make a lead from any of them."""
    Quotation = _quotations()
    linked = set(_linked_map())
    phones = {_digits(l.phone) for l in Lead.objects.all() if _digits(l.phone)}
    q = (request.GET.get("q") or "").strip()
    qs = Quotation.objects.all()
    if q:
        qs = qs.filter(Q(customer_name__icontains=q) | Q(business_name__icontains=q) | Q(offer_no__icontains=q) | Q(phone__icontains=_digits(q) or "@@"))
    rows = [r for r in _rows(qs.order_by("-date", "-id")[:400], {}) if r["id"] not in linked and _digits(r["phone"]) not in phones]
    return render(request, "portal/lead_link.html", {"rows": rows[:80], "q": q, "mode": "unlinked", "total": len(rows)})


@login_required
@require_POST
def from_quotation(request, qid):
    """Makes a lead from an old quotation: name and phone are copied, the lead belongs to the person pressing the button, the stage is not touched."""
    Quotation = _quotations()
    quote = get_object_or_404(Quotation, pk=qid)
    if Lead.objects.filter(quotation_id=quote.pk).exists():
        messages.error(request, "A lead already holds this quotation.")
        return redirect("lead_unlinked")
    lead = Lead.objects.create(customer_name=(quote.customer_name or quote.business_name or "Customer")[:120], phone=(quote.phone or "")[:30],
                               area=(quote.location or "")[:100], need=Lead.CALL, entered_by=request.user, assigned_to=request.user,
                               quotation_id=quote.pk, next_step="Follow up", note="Made from the old quotation %s" % (quote.offer_no or quote.pk))
    _lead_log(lead, request.user, "quote", "made this lead from quotation %s" % (quote.offer_no or quote.pk), alert=False)
    messages.success(request, "Lead made for %s." % lead.customer_name)
    return redirect("lead_unlinked")
