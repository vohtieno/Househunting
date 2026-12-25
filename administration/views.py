from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import OwnerPropertyDoc, OwnerVerification, User
from inquiries.models import Inquiry
from payments.models import MpesaTransaction
from properties.models import Property
from subscriptions.models import SubscriptionPlan

from .forms import AnnouncementForm, PlatformSettingsForm
from .models import Announcement


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------

def _is_admin(user):
    return user.is_authenticated and (
        user.is_superuser or user.role == User.Role.ADMIN
    )


def admin_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not _is_admin(request.user):
            messages.error(request, "Administrator access required.")
            return redirect(reverse("dashboard:home"))
        return view_func(request, *args, **kwargs)
    return _wrapped


def _paginate(request, qs, per_page=20):
    paginator = Paginator(qs, per_page)
    return paginator.get_page(request.GET.get("page"))


def _has_field(model, name):
    return any(f.name == name for f in model._meta.get_fields())


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

@admin_required
def dashboard_view(request):
    plan_count = SubscriptionPlan.objects.count()
    if _has_field(SubscriptionPlan, "is_active"):
        plan_count = SubscriptionPlan.objects.filter(is_active=True).count()

    context = {
        "pending_verifications_count": OwnerVerification.objects.filter(
            status=OwnerVerification.Status.PENDING
        ).count(),
        "pending_properties_count": Property.objects.filter(
            moderation_status=Property.ModerationStatus.PENDING
        ).count(),
        "approved_properties_count": Property.objects.filter(
            moderation_status=Property.ModerationStatus.APPROVED
        ).count(),
        "total_owners_count": User.objects.filter(role=User.Role.OWNER).count(),
        "total_customers_count": User.objects.filter(role=User.Role.CUSTOMER).count(),
        "open_inquiries_count": Inquiry.objects.exclude(
            status=Inquiry.Status.CLOSED
        ).count(),
        "successful_payments_sum": (
            MpesaTransaction.objects.filter(
                status=MpesaTransaction.Status.COMPLETED
            ).aggregate(total=Sum("amount_kes"))["total"] or 0
        ),
        "active_plans_count": plan_count,
        "recent_verifications": (
            OwnerVerification.objects.select_related("user")
            .order_by("-submitted_at")[:5]
        ),
        "recent_properties": (
            Property.objects.select_related("owner").order_by("-created_at")[:5]
        ),
    }
    return render(request, "administration/dashboard.html", context)


# ---------------------------------------------------------------------------
# Owner verifications
# ---------------------------------------------------------------------------

@admin_required
def pending_verifications(request):
    qs = (
        OwnerVerification.objects.filter(status=OwnerVerification.Status.PENDING)
        .select_related("user")
        .order_by("submitted_at")
    )
    page = _paginate(request, qs)
    return render(
        request,
        "administration/verification/pending_verifications.html",
        {"page_obj": page, "verifications": page.object_list},
    )


@admin_required
def all_verifications(request):
    qs = OwnerVerification.objects.select_related("user").order_by("-updated_at")
    status_filter = request.GET.get("status")
    if status_filter in {
        OwnerVerification.Status.PENDING,
        OwnerVerification.Status.VERIFIED,
        OwnerVerification.Status.REJECTED,
    }:
        qs = qs.filter(status=status_filter)
    page = _paginate(request, qs)
    return render(
        request,
        "administration/verification/all_verifications.html",
        {
            "page_obj": page,
            "verifications": page.object_list,
            "status_filter": status_filter or "",
        },
    )


@admin_required
def verification_detail(request, pk):
    verification = get_object_or_404(
        OwnerVerification.objects.select_related("user"), pk=pk
    )
    return render(
        request,
        "administration/verification/verification_detail.html",
        {"verification": verification},
    )


@admin_required
@require_POST
@transaction.atomic
def approve_verification(request, pk):
    verification = get_object_or_404(
        OwnerVerification.objects.select_related("user"), pk=pk
    )

    docs = list(OwnerPropertyDoc.objects.filter(owner=verification.user))

    # Block if any property document is still pending
    pending_docs = [d for d in docs if d.status == OwnerPropertyDoc.Status.PENDING]
    if pending_docs:
        messages.error(
            request,
            "Check on the documents and approve or reject each one first. "
            f"{len(pending_docs)} pending document(s) left.",
        )
        return redirect(
            request.POST.get("next")
            or reverse("administration:verification_detail", args=[pk])
        )

    # Block if any property document was rejected — the account must be rejected too
    rejected_docs = [d for d in docs if d.status == OwnerPropertyDoc.Status.REJECTED]
    if rejected_docs:
        messages.error(
            request,
            "Cannot approve this account — at least one property document is rejected. "
            "The whole account must be rejected.",
        )
        return redirect(
            request.POST.get("next")
            or reverse("administration:verification_detail", args=[pk])
        )

    # All documents must be VERIFIED
    if docs and not all(
        d.is_verified and d.status == OwnerPropertyDoc.Status.VERIFIED for d in docs
    ):
        messages.error(
            request,
            "All property documents must be approved before the account can be verified.",
        )
        return redirect(
            request.POST.get("next")
            or reverse("administration:verification_detail", args=[pk])
        )

    update_fields = ["status", "updated_at"]
    verification.status = OwnerVerification.Status.VERIFIED
    if _has_field(OwnerVerification, "reviewed_by"):
        verification.reviewed_by = request.user
        update_fields.append("reviewed_by")
    verification.save(update_fields=update_fields)

    user = verification.user
    if not user.is_document_verified:
        user.is_document_verified = True
        user.save(update_fields=["is_document_verified"])

    messages.success(request, f"{user.username} verified — owner tools unlocked.")
    return redirect(
        request.POST.get("next")
        or reverse("administration:pending_verifications")
    )


@admin_required
@require_POST
@transaction.atomic
def reject_verification(request, pk):
    verification = get_object_or_404(
        OwnerVerification.objects.select_related("user"), pk=pk
    )
    reason = (request.POST.get("rejection_reason") or "").strip()
    update_fields = ["status", "updated_at"]
    verification.status = OwnerVerification.Status.REJECTED
    if _has_field(OwnerVerification, "rejection_reason") and reason:
        verification.rejection_reason = reason
        update_fields.append("rejection_reason")
    if _has_field(OwnerVerification, "reviewed_by"):
        verification.reviewed_by = request.user
        update_fields.append("reviewed_by")
    verification.save(update_fields=update_fields)

    user = verification.user
    if user.is_document_verified:
        user.is_document_verified = False
        user.save(update_fields=["is_document_verified"])

    messages.warning(request, f"{user.username}'s verification rejected.")
    return redirect(
        request.POST.get("next")
        or reverse("administration:pending_verifications")
    )


@admin_required
@require_POST
@transaction.atomic
def verify_property_doc(request, pk):
    """Approve or reject a single OwnerPropertyDoc.

    Rejecting any document rejects the whole account.
    """
    doc = get_object_or_404(
        OwnerPropertyDoc.objects.select_related("owner"), pk=pk
    )
    action = request.POST.get("action")
    verification = getattr(doc.owner, "owner_verification", None)

    if action == "approve":
        doc.status = OwnerPropertyDoc.Status.VERIFIED
        doc.is_verified = True
        doc.save(update_fields=["status", "is_verified", "updated_at"])
        messages.success(request, f"'{doc.property_label}' approved.")

    elif action == "reject":
        doc.status = OwnerPropertyDoc.Status.REJECTED
        doc.is_verified = False
        doc.save(update_fields=["status", "is_verified", "updated_at"])

        if verification:
            verification.status = OwnerVerification.Status.REJECTED
            verification.save(update_fields=["status", "updated_at"])
        if doc.owner.is_document_verified:
            doc.owner.is_document_verified = False
            doc.owner.save(update_fields=["is_document_verified"])

        messages.error(
            request,
            f"'{doc.property_label}' rejected. The whole account has been rejected.",
        )
    else:
        messages.error(request, "Unknown action.")

    if verification:
        return redirect(
            reverse("administration:verification_detail", args=[verification.pk])
        )
    return redirect(reverse("administration:pending_verifications"))


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

@admin_required
def pending_properties(request):
    qs = (
        Property.objects.filter(
            moderation_status=Property.ModerationStatus.PENDING
        )
        .select_related("owner")
        .prefetch_related("images")
        .order_by("-created_at")
    )
    page = _paginate(request, qs)
    return render(
        request,
        "administration/properties/pending_properties.html",
        {"page_obj": page, "properties": page.object_list},
    )


@admin_required
def all_properties(request):
    qs = (
        Property.objects.select_related("owner")
        .prefetch_related("images")
        .order_by("-created_at")
    )

    status_filter = request.GET.get("status", "")
    if status_filter in {
        Property.ModerationStatus.PENDING,
        Property.ModerationStatus.APPROVED,
        Property.ModerationStatus.REJECTED,
        Property.ModerationStatus.FLAGGED,
    }:
        qs = qs.filter(moderation_status=status_filter)

    search = (request.GET.get("q") or "").strip()
    if search:
        qs = qs.filter(
            Q(title__icontains=search)
            | Q(town_area__icontains=search)
            | Q(county__icontains=search)
            | Q(owner__username__icontains=search)
        )

    page = _paginate(request, qs)
    return render(
        request,
        "administration/properties/all_properties.html",
        {
            "page_obj": page,
            "properties": page.object_list,
            "status_filter": status_filter,
            "search": search,
        },
    )


@admin_required
def property_detail(request, pk):
    prop = get_object_or_404(
        Property.objects.select_related("owner").prefetch_related("images"),
        pk=pk,
    )
    return render(
        request,
        "administration/properties/property_detail.html",
        {"property": prop},
    )


@admin_required
@require_POST
def approve_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.moderation_status = Property.ModerationStatus.APPROVED
    prop.save(update_fields=["moderation_status", "updated_at"])
    messages.success(request, f"'{prop.title}' approved and public.")
    return redirect(
        request.POST.get("next")
        or reverse("administration:pending_properties")
    )


@admin_required
@require_POST
def reject_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.moderation_status = Property.ModerationStatus.REJECTED
    prop.save(update_fields=["moderation_status", "updated_at"])
    messages.warning(request, f"'{prop.title}' rejected.")
    return redirect(
        request.POST.get("next")
        or reverse("administration:pending_properties")
    )


@admin_required
@require_POST
def toggle_featured(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.is_featured = not prop.is_featured
    prop.save(update_fields=["is_featured", "updated_at"])
    messages.success(
        request,
        f"'{prop.title}' is now {'featured' if prop.is_featured else 'not featured'}.",
    )
    return redirect(
        request.POST.get("next") or reverse("administration:all_properties")
    )


@admin_required
@require_POST
def delete_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    title = prop.title
    prop.delete()
    messages.warning(request, f"'{title}' deleted.")
    return redirect(reverse("administration:all_properties"))


# ---------------------------------------------------------------------------
# People — users
# ---------------------------------------------------------------------------

@admin_required
def users_list(request):
    qs = User.objects.all().order_by("-date_joined")

    role_filter = request.GET.get("role", "")
    if role_filter in {User.Role.OWNER, User.Role.CUSTOMER, User.Role.ADMIN}:
        qs = qs.filter(role=role_filter)

    search = (request.GET.get("q") or "").strip()
    if search:
        qs = qs.filter(
            Q(username__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
        )

    page = _paginate(request, qs, per_page=25)
    return render(
        request,
        "administration/people/users_list.html",
        {
            "page_obj": page,
            "users": page.object_list,
            "role_filter": role_filter,
            "search": search,
        },
    )


@admin_required
def user_detail(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    verification = getattr(user_obj, "owner_verification", None)
    properties = Property.objects.filter(owner=user_obj).order_by("-created_at")[:10]
    inquiries = Inquiry.objects.filter(customer=user_obj).order_by("-created_at")[:10]
    property_docs = OwnerPropertyDoc.objects.filter(owner=user_obj).order_by("-created_at")
    return render(
        request,
        "administration/people/user_detail.html",
        {
            "user_obj": user_obj,
            "verification": verification,
            "properties": properties,
            "inquiries": inquiries,
            "property_docs": property_docs,
        },
    )


@admin_required
@require_POST
def toggle_user_active(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    if user_obj == request.user:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect(reverse("administration:user_detail", args=[pk]))

    user_obj.is_active = not user_obj.is_active
    user_obj.save(update_fields=["is_active"])
    messages.success(
        request,
        f"{user_obj.username} is now {'active' if user_obj.is_active else 'inactive'}.",
    )
    return redirect(reverse("administration:user_detail", args=[pk]))


@admin_required
@require_POST
def toggle_document_verified(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    user_obj.is_document_verified = not user_obj.is_document_verified
    user_obj.save(update_fields=["is_document_verified"])
    messages.success(
        request,
        f"{user_obj.username} document verification is now "
        f"{'on' if user_obj.is_document_verified else 'off'}.",
    )
    return redirect(reverse("administration:user_detail", args=[pk]))


# ---------------------------------------------------------------------------
# People — inquiries
# ---------------------------------------------------------------------------

@admin_required
def inquiries_list(request):
    qs = (
        Inquiry.objects.select_related("property", "customer")
        .order_by("-created_at")
    )
    status_filter = request.GET.get("status", "")
    if status_filter in {
        Inquiry.Status.NEW,
        Inquiry.Status.CONTACTED,
        Inquiry.Status.CLOSED,
    }:
        qs = qs.filter(status=status_filter)

    page = _paginate(request, qs)
    return render(
        request,
        "administration/people/inquiries_list.html",
        {
            "page_obj": page,
            "inquiries": page.object_list,
            "status_filter": status_filter,
        },
    )


@admin_required
def inquiry_detail(request, pk):
    inquiry = get_object_or_404(
        Inquiry.objects.select_related(
            "property", "customer", "property__owner"
        ),
        pk=pk,
    )
    return render(
        request,
        "administration/people/inquiry_detail.html",
        {"inquiry": inquiry},
    )


@admin_required
@require_POST
def set_inquiry_status(request, pk):
    inquiry = get_object_or_404(Inquiry, pk=pk)
    new_status = request.POST.get("status")
    if new_status in {
        Inquiry.Status.NEW,
        Inquiry.Status.CONTACTED,
        Inquiry.Status.CLOSED,
    }:
        inquiry.status = new_status
        inquiry.save(update_fields=["status"])
        messages.success(
            request, f"Inquiry marked as {inquiry.get_status_display()}."
        )
    return redirect(reverse("administration:inquiry_detail", args=[pk]))


# ---------------------------------------------------------------------------
# Finance — payments
# ---------------------------------------------------------------------------

@admin_required
def payments_list(request):
    qs = (
        MpesaTransaction.objects.select_related("user", "plan", "property")
        .order_by("-created_at")
    )

    status_filter = request.GET.get("status", "")
    if status_filter in {
        MpesaTransaction.Status.PENDING,
        MpesaTransaction.Status.COMPLETED,
        MpesaTransaction.Status.FAILED,
        MpesaTransaction.Status.CANCELLED,
    }:
        qs = qs.filter(status=status_filter)

    type_filter = request.GET.get("type", "")
    if type_filter in {
        MpesaTransaction.PaymentType.SUBSCRIPTION,
        MpesaTransaction.PaymentType.DEPOSIT,
    }:
        qs = qs.filter(payment_type=type_filter)

    page = _paginate(request, qs)
    totals = qs.aggregate(total=Sum("amount_kes"))["total"] or 0

    return render(
        request,
        "administration/finance/payments_list.html",
        {
            "page_obj": page,
            "transactions": page.object_list,
            "status_filter": status_filter,
            "type_filter": type_filter,
            "totals": totals,
        },
    )


@admin_required
def payment_detail(request, pk):
    tx = get_object_or_404(
        MpesaTransaction.objects.select_related("user", "plan", "property"),
        pk=pk,
    )
    return render(
        request,
        "administration/finance/payment_detail.html",
        {"transaction": tx},
    )


# ---------------------------------------------------------------------------
# Finance — subscription plans
# ---------------------------------------------------------------------------

def _plan_form_class():
    class PlanForm(forms.ModelForm):
        class Meta:
            model = SubscriptionPlan
            fields = "__all__"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            for field in self.fields.values():
                field.widget.attrs.setdefault("class", "form-control")

    return PlanForm


@admin_required
def plans_list(request):
    qs = SubscriptionPlan.objects.all()
    if _has_field(SubscriptionPlan, "price_kes"):
        qs = qs.order_by("price_kes")
    return render(
        request,
        "administration/finance/plans_list.html",
        {"plans": qs},
    )


@admin_required
def plan_create(request):
    PlanForm = _plan_form_class()
    if request.method == "POST":
        form = PlanForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Subscription plan created.")
            return redirect(reverse("administration:plans_list"))
    else:
        form = PlanForm()
    return render(
        request,
        "administration/finance/plan_form.html",
        {"form": form, "is_edit": False},
    )


@admin_required
def plan_edit(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk)
    PlanForm = _plan_form_class()
    if request.method == "POST":
        form = PlanForm(request.POST, instance=plan)
        if form.is_valid():
            form.save()
            messages.success(request, "Subscription plan updated.")
            return redirect(reverse("administration:plans_list"))
    else:
        form = PlanForm(instance=plan)
    return render(
        request,
        "administration/finance/plan_form.html",
        {"form": form, "is_edit": True, "plan": plan},
    )


@admin_required
@require_POST
def plan_delete(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk)
    name = str(plan)
    plan.delete()
    messages.warning(request, f"Plan '{name}' deleted.")
    return redirect(reverse("administration:plans_list"))


# ---------------------------------------------------------------------------
# Communications — announcements
# ---------------------------------------------------------------------------

@admin_required
def announcements_list(request):
    announcements = (
        Announcement.objects.select_related("created_by")
        .order_by("-created_at")
    )
    return render(
        request,
        "administration/communications/announcements_list.html",
        {"announcements": announcements},
    )


@admin_required
def announcement_create(request):
    if request.method == "POST":
        form = AnnouncementForm(request.POST)
        if form.is_valid():
            ann = form.save(commit=False)
            ann.created_by = request.user
            ann.save()
            messages.success(request, "Announcement published.")
            return redirect(reverse("administration:announcements_list"))
    else:
        form = AnnouncementForm()
    return render(
        request,
        "administration/communications/announcement_form.html",
        {"form": form},
    )


@admin_required
@require_POST
def announcement_toggle(request, pk):
    ann = get_object_or_404(Announcement, pk=pk)
    ann.is_active = not ann.is_active
    ann.save(update_fields=["is_active"])
    messages.success(
        request,
        f"'{ann.title}' is now {'active' if ann.is_active else 'inactive'}.",
    )
    return redirect(reverse("administration:announcements_list"))


@admin_required
@require_POST
def announcement_delete(request, pk):
    ann = get_object_or_404(Announcement, pk=pk)
    title = ann.title
    ann.delete()
    messages.warning(request, f"'{title}' deleted.")
    return redirect(reverse("administration:announcements_list"))


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------

@admin_required
def analytics_view(request):
    now = timezone.now()
    last_30 = now - timezone.timedelta(days=30)
    six_months_ago = (now - timezone.timedelta(days=180)).replace(day=1)

    completed_tx = MpesaTransaction.objects.filter(
        status=MpesaTransaction.Status.COMPLETED
    )

    monthly_rows = list(
        completed_tx.filter(created_at__gte=six_months_ago)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(total=Sum("amount_kes"))
        .order_by("month")
    )
    chart_trend_labels = [
        (row["month"].strftime("%b %Y") if row["month"] else "")
        for row in monthly_rows
    ]
    chart_trend_values = [float(row["total"] or 0) for row in monthly_rows]

    chart_status = {
        "Approved": Property.objects.filter(
            moderation_status=Property.ModerationStatus.APPROVED
        ).count(),
        "Pending": Property.objects.filter(
            moderation_status=Property.ModerationStatus.PENDING
        ).count(),
        "Rejected": Property.objects.filter(
            moderation_status=Property.ModerationStatus.REJECTED
        ).count(),
        "Flagged": Property.objects.filter(
            moderation_status=Property.ModerationStatus.FLAGGED
        ).count(),
    }

    chart_roles = {
        "Owners": User.objects.filter(role=User.Role.OWNER).count(),
        "Customers": User.objects.filter(role=User.Role.CUSTOMER).count(),
        "Admins": User.objects.filter(role=User.Role.ADMIN).count(),
    }

    top_locations = list(
        Property.objects.values("county", "town_area")
        .annotate(count=Count("id"))
        .order_by("-count")[:5]
    )
    top_owners = [
        {"username": u.username, "property_count": u.property_count}
        for u in (
            User.objects.filter(role=User.Role.OWNER)
            .annotate(property_count=Count("properties"))
            .order_by("-property_count")[:5]
        )
    ]

    context = {
        "total_properties": Property.objects.count(),
        "approved_properties": chart_status["Approved"],
        "pending_properties": chart_status["Pending"],
        "rejected_properties": chart_status["Rejected"],
        "featured_properties": Property.objects.filter(is_featured=True).count(),

        "total_users": User.objects.count(),
        "total_owners": chart_roles["Owners"],
        "total_customers": chart_roles["Customers"],
        "verified_owners": User.objects.filter(
            role=User.Role.OWNER, is_document_verified=True
        ).count(),
        "new_users_30d": User.objects.filter(date_joined__gte=last_30).count(),

        "pending_verifications": OwnerVerification.objects.filter(
            status=OwnerVerification.Status.PENDING
        ).count(),
        "verified_verifications": OwnerVerification.objects.filter(
            status=OwnerVerification.Status.VERIFIED
        ).count(),

        "total_inquiries": Inquiry.objects.count(),
        "open_inquiries": Inquiry.objects.exclude(
            status=Inquiry.Status.CLOSED
        ).count(),

        "total_revenue": (
            completed_tx.aggregate(total=Sum("amount_kes"))["total"] or 0
        ),
        "revenue_30d": (
            completed_tx.filter(created_at__gte=last_30)
            .aggregate(total=Sum("amount_kes"))["total"] or 0
        ),
        "subscription_revenue": (
            completed_tx.filter(
                payment_type=MpesaTransaction.PaymentType.SUBSCRIPTION
            ).aggregate(total=Sum("amount_kes"))["total"] or 0
        ),
        "deposit_revenue": (
            completed_tx.filter(
                payment_type=MpesaTransaction.PaymentType.DEPOSIT
            ).aggregate(total=Sum("amount_kes"))["total"] or 0
        ),

        "top_locations": top_locations,
        "top_owners": top_owners,

        "chart_trend_labels": chart_trend_labels,
        "chart_trend_values": chart_trend_values,
        "chart_status": chart_status,
        "chart_roles": chart_roles,
    }
    return render(request, "administration/analytics.html", context)


# ---------------------------------------------------------------------------
# Notifications (derived from live data)
# ---------------------------------------------------------------------------

@admin_required
def notifications_view(request):
    notifications = []

    for v in (
        OwnerVerification.objects.filter(
            status=OwnerVerification.Status.PENDING
        )
        .select_related("user")
        .order_by("submitted_at")
    ):
        notifications.append({
            "kind": "verification",
            "title": f"{v.user.username} submitted verification documents",
            "detail": v.national_id,
            "date": v.submitted_at,
            "url": reverse("administration:verification_detail", args=[v.pk]),
            "action": "Review",
            "priority": "high",
        })

    for p in (
        Property.objects.filter(
            moderation_status=Property.ModerationStatus.PENDING
        )
        .select_related("owner")
        .order_by("-created_at")
    ):
        notifications.append({
            "kind": "property",
            "title": f"{p.owner.username} listed a new property",
            "detail": f"{p.title} — {p.town_area}, {p.county}",
            "date": p.created_at,
            "url": reverse("administration:property_detail", args=[p.pk]),
            "action": "Review",
            "priority": "high",
        })

    for i in (
        Inquiry.objects.filter(status=Inquiry.Status.NEW)
        .select_related("property", "customer")
        .order_by("-created_at")[:10]
    ):
        notifications.append({
            "kind": "inquiry",
            "title": f"{i.customer.username} inquired about {i.property.title}",
            "detail": i.message[:120],
            "date": i.created_at,
            "url": reverse("administration:inquiry_detail", args=[i.pk]),
            "action": "View",
            "priority": "medium",
        })

    notifications.sort(key=lambda n: n["date"], reverse=True)
    unread_count = len([n for n in notifications if n["priority"] == "high"])

    return render(
        request,
        "administration/notifications.html",
        {"notifications": notifications, "unread_count": unread_count},
    )


# ---------------------------------------------------------------------------
# Profile / Settings
# ---------------------------------------------------------------------------

@admin_required
def profile_view(request):
    return render(request, "administration/profile.html", {"recent_logins": []})


@admin_required
def settings_view(request):
    if request.method == "POST":
        form = PlatformSettingsForm(request.POST)
        if form.is_valid():
            request.session["platform_settings"] = form.cleaned_data
            messages.success(request, "Settings saved.")
            return redirect(reverse("administration:settings"))
    else:
        saved = request.session.get("platform_settings")
        form = PlatformSettingsForm(initial=saved) if saved else PlatformSettingsForm()

    return render(
        request,
        "administration/settings.html",
        {"form": form},
    )