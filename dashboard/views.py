import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.forms import (
    ALLOWED_DOC_EXTENSIONS,
    MAX_DOC_SIZE,
    PHONE_RE,
    TITLE_DEED_RE,
)
from accounts.models import OwnerPropertyDoc, OwnerVerification, User
from inquiries.models import Inquiry
from properties.models import Property


WIZARD_SESSION_KEY = "owner_verify"
ALLOWED_PAYMENT_METHODS = {"PAYBILL", "TILL", "POCHI", "SEND_MONEY"}


def _owner_is_verified(user):
    verification = OwnerVerification.objects.filter(user=user).first()
    return bool(
        user.is_document_verified
        or (verification and verification.status == OwnerVerification.Status.VERIFIED)
    )


def _owner_guard(request):
    if request.user.role != User.Role.OWNER:
        messages.error(request, "Only House Owner accounts can access this.")
        return redirect(reverse("dashboard:home"))
    if not _owner_is_verified(request.user):
        messages.warning(
            request,
            "Please complete owner verification before using this feature.",
        )
        return redirect(reverse("dashboard:home"))
    return None


def _verify_guard(request):
    if request.user.role != User.Role.OWNER:
        messages.error(request, "Only House Owner accounts can be verified.")
        return redirect(reverse("dashboard:home"))
    if _owner_is_verified(request.user):
        messages.info(request, "Your account is already verified.")
        return redirect(reverse("dashboard:home"))
    return None


def _state(request):
    return request.session.get(WIZARD_SESSION_KEY, {})


def _save_state(request, data):
    request.session[WIZARD_SESSION_KEY] = data
    request.session.modified = True


def _clear_state(request):
    request.session.pop(WIZARD_SESSION_KEY, None)


def _sync_locks_for(user):
    allowed = user.listing_limit()
    qs = Property.objects.filter(
        owner=user,
        moderation_status__in=[
            Property.ModerationStatus.PENDING,
            Property.ModerationStatus.APPROVED,
        ],
    ).order_by("created_at")
    for idx, p in enumerate(qs):
        should_lock = idx >= allowed
        if p.is_locked != should_lock:
            p.is_locked = should_lock
            p.save(update_fields=["is_locked"])


@login_required
def home_view(request):
    user = request.user

    if user.role == User.Role.ADMIN or user.is_superuser:
        return redirect(reverse("administration:dashboard"))

    if user.role == User.Role.OWNER:
        verification = OwnerVerification.objects.filter(user=user).first()
        is_verified = _owner_is_verified(user)

        if not is_verified:
            return render(
                request,
                "dashboard/owner_dashboard.html",
                {
                    "is_verified": False,
                    "verification": verification,
                    "properties": [],
                    "properties_count": 0,
                    "approved_count": 0,
                    "pending_count": 0,
                    "rejected_count": 0,
                    "inquiries_count": 0,
                    "subscription_active": user.has_active_subscription(),
                    "listing_limit": user.listing_limit(),
                },
            )

        _sync_locks_for(user)
        properties = Property.objects.filter(owner=user)
        return render(
            request,
            "dashboard/owner_dashboard.html",
            {
                "is_verified": True,
                "verification": verification,
                "properties": list(properties),
                "properties_count": properties.count(),
                "approved_count": properties.filter(
                    moderation_status=Property.ModerationStatus.APPROVED
                ).count(),
                "pending_count": properties.filter(
                    moderation_status=Property.ModerationStatus.PENDING
                ).count(),
                "rejected_count": properties.filter(
                    moderation_status=Property.ModerationStatus.REJECTED
                ).count(),
                "inquiries_count": Inquiry.objects.filter(property__owner=user).count(),
                "subscription_active": user.has_active_subscription(),
                "listing_limit": user.listing_limit(),
            },
        )

    return render(request, "dashboard/home.html", {"role_label": "Tenant"})


# ---------------------------------------------------------------------------
# Verification wizard — 3 steps
# ---------------------------------------------------------------------------

@login_required
def verify_start(request):
    guard = _verify_guard(request)
    if guard:
        return guard

    state = _state(request)

    if request.method == "POST":
        accepted = request.POST.get("terms_agree") == "yes"
        nid = (request.POST.get("national_id") or "").strip()
        upload = request.FILES.get("id_card_document") or None
        owner_phone = re.sub(r"\s+", "", (request.POST.get("owner_phone") or "").strip())
        chief_phone = re.sub(r"\s+", "", (request.POST.get("chief_phone") or "").strip())

        errors = []
        if not accepted:
            errors.append("You must accept the Terms & Disclaimer.")
        if not nid.isdigit() or not (6 <= len(nid) <= 10):
            errors.append("Enter a valid National ID number (6-10 digits).")
        if not upload and not state.get("id_card_document"):
            errors.append("Upload your ID card.")
        elif upload:
            if not upload.name.lower().endswith(ALLOWED_DOC_EXTENSIONS):
                errors.append("ID card must be PDF, JPG, or PNG.")
            elif upload.size > MAX_DOC_SIZE:
                errors.append("ID card file size must be under 10 MB.")
        if not PHONE_RE.match(owner_phone):
            errors.append("Enter a valid Kenyan phone number for yourself.")
        if not PHONE_RE.match(chief_phone):
            errors.append("Enter a valid Kenyan phone number for the area Chief.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            state["terms_accepted"] = True
            state["national_id"] = nid
            state["owner_phone"] = owner_phone
            state["chief_phone"] = chief_phone
            if upload:
                name = f"owner_verifications/wizard/{request.user.id}_id_{upload.name}"
                state["id_card_document"] = default_storage.save(
                    name, ContentFile(upload.read())
                )
            _save_state(request, state)
            return redirect(reverse("dashboard:verify_property"))

    return render(
        request,
        "dashboard/owner/verify/step1_identity.html",
        {"state": state, "step": 1, "total": 3},
    )


@login_required
def verify_property(request):
    guard = _verify_guard(request)
    if guard:
        return guard

    state = _state(request)
    if not state.get("terms_accepted"):
        return redirect(reverse("dashboard:verify_start"))

    if request.method == "POST":
        payment_method = (request.POST.get("payment_method") or "").strip().upper()
        payment_number = re.sub(
            r"\s+", "", (request.POST.get("payment_number") or "").strip()
        )
        payment_account_number = re.sub(
            r"\s+", "", (request.POST.get("payment_account_number") or "").strip()
        )
        payment_account_name = (request.POST.get("payment_account_name") or "").strip()
        uses_agent = request.POST.get("uses_agent") == "yes"
        agent_name = (request.POST.get("agent_name") or "").strip()
        agent_phone = re.sub(r"\s+", "", (request.POST.get("agent_phone") or "").strip())

        errors = []
        if payment_method not in ALLOWED_PAYMENT_METHODS:
            errors.append(
                "Choose a payment method (Paybill, Till, Pochi, or Send Money)."
            )

        if payment_method == "PAYBILL":
            if not payment_number or not payment_number.isdigit() or not (5 <= len(payment_number) <= 15):
                errors.append("Paybill number must be digits (5–15 characters).")
            if not payment_account_number:
                errors.append("Enter the account number for the Paybill.")
            if not payment_account_name:
                errors.append("Enter the account name registered on the Paybill.")

        elif payment_method == "TILL":
            if not payment_number or not payment_number.isdigit() or not (5 <= len(payment_number) <= 15):
                errors.append("Till number must be digits (5–15 characters).")
            if not payment_account_name:
                errors.append("Enter the business name registered on the Till.")

        elif payment_method == "POCHI":
            if not payment_number or not payment_number.isdigit() or not (5 <= len(payment_number) <= 15):
                errors.append("Pochi number must be digits (5–15 characters).")
            if not payment_account_name:
                errors.append("Enter the name registered on the Pochi number.")

        elif payment_method == "SEND_MONEY":
            if not PHONE_RE.match(payment_number):
                errors.append("Send Money requires a valid Kenyan phone number.")
            if not payment_account_name:
                errors.append("Enter the name registered on this phone number.")

        if uses_agent:
            if not agent_name:
                errors.append("Enter the agent's name.")
            if not PHONE_RE.match(agent_phone):
                errors.append("Enter a valid Kenyan phone number for the agent.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            state["payment_method"] = payment_method
            state["payment_number"] = payment_number
            state["payment_account_number"] = payment_account_number
            state["payment_account_name"] = payment_account_name
            state["uses_agent"] = uses_agent
            state["agent_name"] = agent_name if uses_agent else ""
            state["agent_phone"] = agent_phone if uses_agent else ""
            _save_state(request, state)
            return redirect(reverse("dashboard:verify_documents"))

    return render(
        request,
        "dashboard/owner/verify/step2_property.html",
        {"state": state, "step": 2, "total": 3},
    )


@login_required
def verify_documents(request):
    guard = _verify_guard(request)
    if guard:
        return guard

    state = _state(request)
    if not state.get("payment_method"):
        return redirect(reverse("dashboard:verify_start"))

    if request.method == "POST":
        full_name = (request.POST.get("signed_full_name") or "").strip()
        agree = request.POST.get("final_agree") == "yes"

        labels = request.POST.getlist("property_label")
        addresses = request.POST.getlist("property_address")
        deed_numbers = request.POST.getlist("title_deed_number")
        title_files = request.FILES.getlist("title_deed_document")
        house_files = request.FILES.getlist("house_document")

        errors = []
        if not full_name:
            errors.append("Type your full legal name to sign.")
        if not agree:
            errors.append("You must accept the Terms & Disclaimer.")
        if not labels:
            errors.append("Add at least one property document set.")
        else:
            if len(title_files) < len(labels):
                errors.append("Upload a title deed for each property.")
            if len(house_files) < len(labels):
                errors.append("Upload a house document for each property.")
            while len(deed_numbers) < len(labels):
                deed_numbers.append("")

            for i, (label, addr, deed_no) in enumerate(
                zip(labels, addresses, deed_numbers)
            ):
                if not label.strip():
                    errors.append(f"Property #{i + 1}: enter a label.")
                if not addr.strip():
                    errors.append(f"Property #{i + 1}: enter an address.")
                if not deed_no.strip():
                    errors.append(f"Property #{i + 1}: enter the title deed number.")
                elif not TITLE_DEED_RE.match(deed_no.strip()):
                    errors.append(
                        f"Property #{i + 1}: title deed number may only contain "
                        f"letters, numbers, slashes, dashes, dots and spaces (3-80 chars)."
                    )

        for f in title_files + house_files:
            if f and not f.name.lower().endswith(ALLOWED_DOC_EXTENSIONS):
                errors.append(f"{f.name}: must be PDF, JPG, or PNG.")
            if f and f.size > MAX_DOC_SIZE:
                errors.append(f"{f.name}: file size over 10 MB.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            existing_numbers = set(
                OwnerPropertyDoc.objects.filter(owner=request.user).values_list(
                    "title_deed_number", flat=True
                )
            )
            submitted_numbers = [d.strip() for d in deed_numbers]
            dups_existing = [n for n in submitted_numbers if n in existing_numbers]
            if dups_existing:
                messages.error(
                    request,
                    f"Duplicate title deed number(s): {', '.join(dups_existing)}. "
                    f"Each property must have a unique title deed number.",
                )
                return render(
                    request,
                    "dashboard/owner/verify/step3_documents.html",
                    {"state": state, "step": 3, "total": 3},
                )
            if len(set(submitted_numbers)) != len(submitted_numbers):
                messages.error(
                    request,
                    "Duplicate title deed numbers within the submitted rows — "
                    "each property must be unique.",
                )
                return render(
                    request,
                    "dashboard/owner/verify/step3_documents.html",
                    {"state": state, "step": 3, "total": 3},
                )

            verification, _ = OwnerVerification.objects.get_or_create(
                user=request.user
            )
            verification.national_id = state["national_id"]
            verification.chief_phone = state["chief_phone"]
            verification.terms_accepted = True
            verification.signed_full_name = full_name
            verification.terms_signed_at = timezone.now()
            verification.status = OwnerVerification.Status.PENDING
            if state.get("id_card_document"):
                id_file = default_storage.open(state["id_card_document"], "rb")
                verification.id_card_document.save(
                    state["id_card_document"].split("/")[-1], id_file, save=False
                )
            verification.save()

            for label, addr, deed_no, title_f, house_f in zip(
                labels, addresses, deed_numbers, title_files, house_files
            ):
                doc = OwnerPropertyDoc(owner=request.user)
                doc.property_label = label.strip()
                doc.property_address = addr.strip()
                doc.title_deed_number = deed_no.strip()
                doc.title_deed_document.save(title_f.name, title_f, save=False)
                doc.house_document.save(house_f.name, house_f, save=False)
                doc.status = OwnerPropertyDoc.Status.PENDING
                doc.is_verified = False
                doc.save()

            user = request.user
            user.phone = state.get("owner_phone", user.phone)
            user.payment_method = state.get("payment_method", "")
            user.payment_number = state.get("payment_number", "")
            user.payment_account_number = state.get("payment_account_number", "")
            user.payment_account_name = state.get("payment_account_name", "")
            user.uses_agent = bool(state.get("uses_agent"))
            user.agent_name = state.get("agent_name", "")
            user.agent_phone = state.get("agent_phone", "")
            if user.is_document_verified:
                user.is_document_verified = False
            user.save(
                update_fields=[
                    "phone", "payment_method", "payment_number",
                    "payment_account_number", "payment_account_name",
                    "uses_agent", "agent_name", "agent_phone",
                    "is_document_verified",
                ]
            )

            _clear_state(request)
            messages.success(
                request,
                "Verification submitted. An administrator will review your documents.",
            )
            return redirect(reverse("dashboard:home"))

    return render(
        request,
        "dashboard/owner/verify/step3_documents.html",
        {"state": state, "step": 3, "total": 3},
    )


# --- Listings / inquiries / settings / notifications ---

@login_required
def my_listings(request):
    guard = _owner_guard(request)
    if guard:
        return guard
    _sync_locks_for(request.user)
    qs = (
        Property.objects.filter(owner=request.user)
        .prefetch_related("images")
        .order_by("-created_at")
    )
    status_filter = request.GET.get("status", "")
    if status_filter in {
        Property.ModerationStatus.PENDING,
        Property.ModerationStatus.APPROVED,
        Property.ModerationStatus.REJECTED,
    }:
        qs = qs.filter(moderation_status=status_filter)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/owner/my_listings.html",
        {"page_obj": page, "properties": page.object_list, "status_filter": status_filter},
    )


@login_required
def owner_inquiries(request):
    guard = _owner_guard(request)
    if guard:
        return guard
    qs = (
        Inquiry.objects.filter(property__owner=request.user)
        .select_related("property", "customer")
        .order_by("-created_at")
    )
    status_filter = request.GET.get("status", "")
    if status_filter in {
        Inquiry.Status.NEW,
        Inquiry.Status.CONTACTED,
        Inquiry.Status.CLOSED,
    }:
        qs = qs.filter(status=status_filter)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/owner/inquiries.html",
        {"page_obj": page, "inquiries": page.object_list, "status_filter": status_filter},
    )


@login_required
@require_POST
def owner_inquiry_reply(request, pk):
    guard = _owner_guard(request)
    if guard:
        return guard
    inquiry = get_object_or_404(Inquiry, pk=pk, property__owner=request.user)
    reply = (request.POST.get("reply") or "").strip()
    if not reply:
        messages.error(request, "Reply cannot be empty.")
        return redirect(reverse("dashboard:inquiries"))
    inquiry.owner_reply = reply
    inquiry.replied_at = timezone.now()
    inquiry.status = Inquiry.Status.CONTACTED
    inquiry.save(update_fields=["owner_reply", "replied_at", "status"])
    messages.success(request, "Reply sent.")
    return redirect(reverse("dashboard:inquiries"))


@login_required
def owner_settings(request):
    if request.user.role != User.Role.OWNER:
        return redirect(reverse("dashboard:home"))
    user = request.user
    if request.method == "POST":
        user.first_name = (request.POST.get("first_name") or "").strip()
        user.last_name = (request.POST.get("last_name") or "").strip()
        user.phone = (request.POST.get("phone") or "").strip()
        user.preferred_location = (request.POST.get("preferred_location") or "").strip()
        budget_raw = (request.POST.get("budget") or "").strip()
        if budget_raw:
            try:
                user.budget = budget_raw
            except Exception:
                messages.error(request, "Budget must be a number.")
                return redirect(reverse("dashboard:settings"))
        else:
            user.budget = None
        user.save(
            update_fields=[
                "first_name", "last_name", "phone", "preferred_location", "budget",
            ]
        )
        messages.success(request, "Profile updated.")
        return redirect(reverse("dashboard:settings"))
    return render(request, "dashboard/owner/settings.html", {"owner": user})


@login_required
def owner_notifications(request):
    if request.user.role != User.Role.OWNER:
        return redirect(reverse("dashboard:home"))
    items = []
    for p in Property.objects.filter(owner=request.user).order_by("-updated_at")[:20]:
        if p.moderation_status == Property.ModerationStatus.APPROVED:
            items.append({
                "kind": "property", "title": f"'{p.title}' approved",
                "detail": f"{p.town_area}, {p.county}", "date": p.updated_at,
                "url": reverse("properties:manage", args=[p.pk]), "priority": "low",
            })
        elif p.moderation_status == Property.ModerationStatus.REJECTED:
            items.append({
                "kind": "property", "title": f"'{p.title}' rejected",
                "detail": "Review and resubmit.", "date": p.updated_at,
                "url": reverse("properties:edit", args=[p.pk]), "priority": "high",
            })
        elif p.moderation_status == Property.ModerationStatus.PENDING:
            items.append({
                "kind": "property", "title": f"'{p.title}' pending review",
                "detail": "Awaiting admin review.", "date": p.updated_at,
                "url": reverse("properties:manage", args=[p.pk]), "priority": "medium",
            })
    for i in Inquiry.objects.filter(
        property__owner=request.user, status=Inquiry.Status.NEW
    ):
        items.append({
            "kind": "inquiry", "title": f"New inquiry on '{i.property.title}'",
            "detail": i.message[:120], "date": i.created_at,
            "url": reverse("dashboard:inquiries"), "priority": "high",
        })
    items.sort(key=lambda x: x["date"], reverse=True)
    unread = len([n for n in items if n["priority"] == "high"])
    return render(
        request,
        "dashboard/owner/notifications.html",
        {"notifications": items, "unread_count": unread},
    )