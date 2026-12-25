from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.forms import OwnerVerificationForm
from accounts.models import OwnerVerification, User
from inquiries.models import Inquiry
from payments.models import MpesaTransaction
from properties.models import Property
from subscriptions.models import SubscriptionPlan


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
        should = idx >= allowed
        if p.is_locked != should:
            p.is_locked = should
            p.save(update_fields=["is_locked"])


@login_required
def home_view(request):
    user = request.user

    if user.role == User.Role.ADMIN or user.is_superuser:
        return redirect(reverse("administration:dashboard"))

    if user.role == User.Role.OWNER:
        verification = OwnerVerification.objects.filter(user=user).first()
        is_verified = _owner_is_verified(user)

        if request.method == "POST":
            form = OwnerVerificationForm(
                request.POST, request.FILES, instance=verification
            )
            if form.is_valid():
                record = form.save(commit=False)
                record.user = user
                record.status = OwnerVerification.Status.PENDING
                record.save()

                if user.is_document_verified:
                    user.is_document_verified = False
                    user.save(update_fields=["is_document_verified"])

                messages.success(
                    request,
                    "Verification details submitted. An administrator will review your documents.",
                )
                return redirect(reverse("dashboard:home"))
        else:
            form = OwnerVerificationForm(instance=verification)

        _sync_locks_for(user)
        properties = Property.objects.filter(owner=user)
        context = {
            "is_verified": is_verified,
            "verification": verification,
            "verification_form": form,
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
        }
        return render(request, "dashboard/owner_dashboard.html", context)

    return render(request, "dashboard/home.html", {"role_label": "Tenant"})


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
        user.save(update_fields=[
            "first_name", "last_name", "phone", "preferred_location", "budget",
        ])
        messages.success(request, "Profile updated.")
        return redirect(reverse("dashboard:settings"))

    return render(request, "dashboard/owner/settings.html", {"owner": user})


@login_required
def owner_subscription(request):
    if request.user.role != User.Role.OWNER:
        return redirect(reverse("dashboard:home"))

    return render(
        request,
        "dashboard/owner/subscription.html",
        {
            "plans": SubscriptionPlan.objects.filter(is_active=True),
            "current": request.user.current_subscription(),
            "limit": request.user.listing_limit(),
        },
    )


@login_required
@require_POST
def owner_subscription_pay(request):
    plan = SubscriptionPlan.objects.filter(
        pk=request.POST.get("plan_id"), is_active=True
    ).first()
    if not plan:
        messages.error(request, "Choose a plan.")
        return redirect(reverse("dashboard:subscription"))

    MpesaTransaction.objects.create(
        user=request.user,
        payment_type=MpesaTransaction.PaymentType.SUBSCRIPTION,
        plan=plan,
        phone_number=request.user.phone or request.POST.get("phone", ""),
        amount_kes=plan.price_kes,
        status=MpesaTransaction.Status.PENDING,
    )
    messages.success(
        request,
        "Payment initiated. Your plan activates once M-Pesa confirms.",
    )
    return redirect(reverse("dashboard:subscription"))


@login_required
def owner_notifications(request):
    if request.user.role != User.Role.OWNER:
        return redirect(reverse("dashboard:home"))

    items = []
    for p in Property.objects.filter(owner=request.user).order_by("-updated_at")[:20]:
        if p.moderation_status == Property.ModerationStatus.APPROVED:
            items.append({"kind": "property", "title": f"'{p.title}' approved",
                          "detail": f"{p.town_area}, {p.county}",
                          "date": p.updated_at,
                          "url": reverse("properties:manage", args=[p.pk]),
                          "priority": "low"})
        elif p.moderation_status == Property.ModerationStatus.REJECTED:
            items.append({"kind": "property", "title": f"'{p.title}' rejected",
                          "detail": "Review and resubmit.", "date": p.updated_at,
                          "url": reverse("properties:edit", args=[p.pk]),
                          "priority": "high"})
        elif p.moderation_status == Property.ModerationStatus.PENDING:
            items.append({"kind": "property", "title": f"'{p.title}' pending review",
                          "detail": "Awaiting admin review.", "date": p.updated_at,
                          "url": reverse("properties:manage", args=[p.pk]),
                          "priority": "medium"})

    for i in Inquiry.objects.filter(property__owner=request.user, status=Inquiry.Status.NEW):
        items.append({"kind": "inquiry",
                      "title": f"New inquiry on '{i.property.title}'",
                      "detail": i.message[:120], "date": i.created_at,
                      "url": reverse("dashboard:inquiries"),
                      "priority": "high"})

    items.sort(key=lambda x: x["date"], reverse=True)
    unread = len([n for n in items if n["priority"] == "high"])
    return render(
        request,
        "dashboard/owner/notifications.html",
        {"notifications": items, "unread_count": unread},
    )