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
    OwnerVerificationForm,
)
from accounts.models import OwnerVerification, User
from inquiries.models import Inquiry
from properties.models import Property


WIZARD_SESSION_KEY = "owner_verify"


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


# --- Verify wizard ---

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
        address = (request.POST.get("property_address") or "").strip()
        payment_method = (request.POST.get("payment_method") or "").strip().upper()
        payment_number = (request.POST.get("payment_number") or "").strip()
        payment_account_name = (request.POST.get("payment_account_name") or "").strip()
        uses_agent = request.POST.get("uses_agent") == "yes"
        agent_name = (request.POST.get("agent_name") or "").strip()
        agent_phone = re.sub(r"\s+", "", (request.POST.get("agent_phone") or "").strip())

        errors = []
        if len(address) < 3:
            errors.append("Enter the property's town or area.")
        if payment_method not in {"PAYBILL", "TILL"}:
            errors.append("Choose a payment method (Paybill or Till).")
        if not payment_number:
            errors.append("Enter the Paybill/Till number.")
        if not payment_account_name:
            errors.append("Enter the account name for this number.")
        if uses_agent:
            if not agent_name:
                errors.append("Enter the agent's name.")
            if not PHONE_RE.match(agent_phone):
                errors.append("Enter a valid Kenyan phone number for the agent.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            state["property_address"] = address
            state["payment_method"] = payment_method
            state["payment_number"] = payment_number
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
    if not state.get("property_address"):
        return redirect(reverse("dashboard:verify_start"))

    if request.method == "POST":
        title_upload = request.FILES.get("title_deed_document") or None
        house_upload = request.FILES.get("house_document") or None
        full_name = (request.POST.get("signed_full_name") or "").strip()
        agree = request.POST.get("final_agree") == "yes"

        errors = []
        if not title_upload and not state.get("title_deed_document"):
            errors.append("Upload the Title Deed / Land Search document.")
        elif title_upload:
            if not title_upload.name.lower().endswith(ALLOWED_DOC_EXTENSIONS):
                errors.append("Title Deed must be PDF, JPG, or PNG.")
            elif title_upload.size > MAX_DOC_SIZE:
                errors.append("Title Deed file must be under 10 MB.")

        if not house_upload and not state.get("house_document"):
            errors.append("Upload a house ownership document.")
        elif house_upload:
            if not house_upload.name.lower().endswith(ALLOWED_DOC_EXTENSIONS):
                errors.append("House document must be PDF, JPG, or PNG.")
            elif house_upload.size > MAX_DOC_SIZE:
                errors.append("House document file must be under 10 MB.")

        if not full_name:
            errors.append("Type your full legal name to sign.")
        if not agree:
            errors.append("You must accept the Terms & Disclaimer.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            if title_upload:
                name = f"owner_verifications/wizard/{request.user.id}_title_{title_upload.name}"
                state["title_deed_document"] = default_storage.save(
                    name, ContentFile(title_upload.read())
                )
            if house_upload:
                name = f"owner_verifications/wizard/{request.user.id}_house_{house_upload.name}"
                state["house_document"] = default_storage.save(
                    name, ContentFile(house_upload.read())
                )

            try:
                title_file = default_storage.open(state["title_deed_document"], "rb")
                title_file.name = state["title_deed_document"].split("/")[-1]
                house_file = default_storage.open(state["house_document"], "rb")
                house_file.name = state["house_document"].split("/")[-1]

                files = {
                    "title_deed_document": title_file,
                    "house_document": house_file,
                }
                if state.get("id_card_document"):
                    id_file = default_storage.open(state["id_card_document"], "rb")
                    id_file.name = state["id_card_document"].split("/")[-1]
                    files["id_card_document"] = id_file

                existing = OwnerVerification.objects.filter(user=request.user).first()
                form = OwnerVerificationForm(
                    data={
                        "national_id": state["national_id"],
                        "chief_phone": state["chief_phone"],
                        "property_address": state["property_address"],
                        "signed_full_name": full_name,
                    },
                    files=files,
                    instance=existing,
                )
                if not form.is_valid():
                    for field, errs in form.errors.items():
                        for e in errs:
                            messages.error(request, f"{field}: {e}")
                    return render(
                        request,
                        "dashboard/owner/verify/step3_documents.html",
                        {"state": state, "step": 3, "total": 3},
                    )

                record = form.save(commit=False)
                record.user = request.user
                record.status = OwnerVerification.Status.PENDING
                record.terms_accepted = True
                record.signed_full_name = full_name
                record.terms_signed_at = timezone.now()
                if state.get("id_card_document"):
                    record.id_card_document.name = state["id_card_document"]
                record.save()

                user = request.user
                user.phone = state.get("owner_phone", user.phone)
                user.payment_method = state.get("payment_method", "")
                user.payment_number = state.get("payment_number", "")
                user.payment_account_name = state.get("payment_account_name", "")
                user.uses_agent = bool(state.get("uses_agent"))
                user.agent_name = state.get("agent_name", "")
                user.agent_phone = state.get("agent_phone", "")
                if user.is_document_verified:
                    user.is_document_verified = False
                user.save(
                    update_fields=[
                        "phone", "payment_method", "payment_number",
                        "payment_account_name", "uses_agent",
                        "agent_name", "agent_phone", "is_document_verified",
                    ]
                )

                _clear_state(request)
                messages.success(
                    request,
                    "Verification submitted. An administrator will review your documents.",
                )
                return redirect(reverse("dashboard:home"))
            except Exception as e:
                messages.error(request, f"Something went wrong: {e}")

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