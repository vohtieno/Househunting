from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import OwnerVerification, User
from inquiries.models import Inquiry
from payments.models import MpesaTransaction
from properties.models import Property
from subscriptions.models import SubscriptionPlan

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


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

@admin_required
def dashboard_view(request):
    stats = {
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
        "successful_payments_sum": MpesaTransaction.objects.filter(
            status=MpesaTransaction.Status.COMPLETED
        ).aggregate(total=Sum("amount_kes"))["total"] or 0,
        "active_plans_count": SubscriptionPlan.objects.filter(
            is_active=True
        ).count() if hasattr(SubscriptionPlan, "is_active") else SubscriptionPlan.objects.count(),
    }
    recent_verifications = (
        OwnerVerification.objects.select_related("user")
        .order_by("-submitted_at")[:5]
    )
    recent_properties = (
        Property.objects.select_related("owner")
        .order_by("-created_at")[:5]
    )
    return render(
        request,
        "administration/dashboard.html",
        {
            **stats,
            "recent_verifications": recent_verifications,
            "recent_properties": recent_properties,
        },
    )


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
        "administration/pending_verifications.html",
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
        "administration/all_verifications.html",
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
        "administration/verification_detail.html",
        {"verification": verification},
    )


@admin_required
@require_POST
@transaction.atomic
def approve_verification(request, pk):
    verification = get_object_or_404(
        OwnerVerification.objects.select_related("user"), pk=pk
    )
    verification.status = OwnerVerification.Status.VERIFIED
    verification.save(update_fields=["status", "updated_at"])

    user = verification.user
    if not user.is_document_verified:
        user.is_document_verified = True
        user.save(update_fields=["is_document_verified"])

    messages.success(
        request,
        f"{user.username} verified — owner tools unlocked.",
    )
    return redirect(request.POST.get("next") or reverse("administration:pending_verifications"))


@admin_required
@require_POST
@transaction.atomic
def reject_verification(request, pk):
    verification = get_object_or_404(
        OwnerVerification.objects.select_related("user"), pk=pk
    )
    verification.status = OwnerVerification.Status.REJECTED
    verification.save(update_fields=["status", "updated_at"])

    user = verification.user
    if user.is_document_verified:
        user.is_document_verified = False
        user.save(update_fields=["is_document_verified"])

    messages.warning(request, f"{user.username}'s verification rejected.")
    return redirect(request.POST.get("next") or reverse("administration:pending_verifications"))


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

@admin_required
def pending_properties(request):
    qs = (
        Property.objects.filter(moderation_status=Property.ModerationStatus.PENDING)
        .select_related("owner")
        .prefetch_related("images")
        .order_by("-created_at")
    )
    page = _paginate(request, qs)
    return render(
        request,
        "administration/pending_properties.html",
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
        "administration/all_properties.html",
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
        "administration/property_detail.html",
        {"property": prop},
    )


@admin_required
@require_POST
def approve_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.moderation_status = Property.ModerationStatus.APPROVED
    prop.save(update_fields=["moderation_status", "updated_at"])
    messages.success(request, f"'{prop.title}' approved and public.")
    return redirect(request.POST.get("next") or reverse("administration:pending_properties"))


@admin_required
@require_POST
def reject_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.moderation_status = Property.ModerationStatus.REJECTED
    prop.save(update_fields=["moderation_status", "updated_at"])
    messages.warning(request, f"'{prop.title}' rejected.")
    return redirect(request.POST.get("next") or reverse("administration:pending_properties"))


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
    return redirect(request.POST.get("next") or reverse("administration:all_properties"))


@admin_required
@require_POST
def delete_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    title = prop.title
    prop.delete()
    messages.warning(request, f"'{title}' deleted.")
    return redirect(reverse("administration:all_properties"))


# ---------------------------------------------------------------------------
# Users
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
        "administration/users_list.html",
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
    return render(
        request,
        "administration/user_detail.html",
        {
            "user_obj": user_obj,
            "verification": verification,
            "properties": properties,
            "inquiries": inquiries,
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
# Inquiries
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
        "administration/inquiries_list.html",
        {
            "page_obj": page,
            "inquiries": page.object_list,
            "status_filter": status_filter,
        },
    )


@admin_required
def inquiry_detail(request, pk):
    inquiry = get_object_or_404(
        Inquiry.objects.select_related("property", "customer", "property__owner"),
        pk=pk,
    )
    return render(
        request,
        "administration/inquiry_detail.html",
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
        messages.success(request, f"Inquiry marked as {inquiry.get_status_display()}.")
    return redirect(reverse("administration:inquiry_detail", args=[pk]))


# ---------------------------------------------------------------------------
# Payments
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
        "administration/payments_list.html",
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
        "administration/payment_detail.html",
        {"transaction": tx},
    )


# ---------------------------------------------------------------------------
# Subscriptions
# ---------------------------------------------------------------------------

class SubscriptionPlanForm(forms.ModelForm):
    class Meta:
        model = SubscriptionPlan
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


@admin_required
def plans_list(request):
    plans = SubscriptionPlan.objects.order_by("price_kes" if hasattr(SubscriptionPlan, "price_kes") else "id")
    return render(
        request,
        "administration/plans_list.html",
        {"plans": plans},
    )


@admin_required
def plan_create(request):
    if request.method == "POST":
        form = SubscriptionPlanForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Subscription plan created.")
            return redirect(reverse("administration:plans_list"))
    else:
        form = SubscriptionPlanForm()
    return render(
        request,
        "administration/plan_form.html",
        {"form": form, "is_edit": False},
    )


@admin_required
def plan_edit(request, pk):
    plan = get_object_or_404(SubscriptionPlan, pk=pk)
    if request.method == "POST":
        form = SubscriptionPlanForm(request.POST, instance=plan)
        if form.is_valid():
            form.save()
            messages.success(request, "Subscription plan updated.")
            return redirect(reverse("administration:plans_list"))
    else:
        form = SubscriptionPlanForm(instance=plan)
    return render(
        request,
        "administration/plan_form.html",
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
# Announcements
# ---------------------------------------------------------------------------

class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "message", "audience_role", "is_active"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


@admin_required
def announcements_list(request):
    announcements = Announcement.objects.select_related("created_by").order_by("-created_at")
    return render(
        request,
        "administration/announcements_list.html",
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
        "administration/announcement_form.html",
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