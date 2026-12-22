from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import OwnerVerification, User
from properties.models import Property


def _is_admin(user):
    return user.is_authenticated and (
        user.is_superuser or user.role == User.Role.ADMIN
    )


def admin_required(view_func):
    """Redirect non-admins away from administration views."""
    from functools import wraps

    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not _is_admin(request.user):
            messages.error(request, "Administrator access required.")
            return redirect(reverse("dashboard:home"))
        return view_func(request, *args, **kwargs)

    return _wrapped


@admin_required
def dashboard_view(request):
    """Administration overview with counts and quick links."""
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
    }
    return render(request, "administration/dashboard.html", context)


# ---------------------------------------------------------------------------
# Owner verification
# ---------------------------------------------------------------------------

@admin_required
def pending_verifications(request):
    qs = (
        OwnerVerification.objects.filter(status=OwnerVerification.Status.PENDING)
        .select_related("user")
        .order_by("submitted_at")
    )
    paginator = Paginator(qs, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "administration/pending_verifications.html",
        {"page_obj": page, "verifications": page.object_list},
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

    if verification.status == OwnerVerification.Status.VERIFIED:
        messages.info(request, "This owner is already verified.")
        return redirect(reverse("administration:pending_verifications"))

    verification.status = OwnerVerification.Status.VERIFIED
    verification.save(update_fields=["status", "updated_at"])

    # Keep the User flag in sync so `is_verified` is true either way.
    user = verification.user
    if not user.is_document_verified:
        user.is_document_verified = True
        user.save(update_fields=["is_document_verified"])

    messages.success(
        request,
        f"{user.username} has been verified. Their owner tools are now unlocked.",
    )
    return redirect(reverse("administration:pending_verifications"))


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

    messages.warning(
        request,
        f"{user.username}'s verification was rejected. They can resubmit.",
    )
    return redirect(reverse("administration:pending_verifications"))


# ---------------------------------------------------------------------------
# Property moderation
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
    paginator = Paginator(qs, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "administration/pending_properties.html",
        {"page_obj": page, "properties": page.object_list},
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
@transaction.atomic
def approve_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.moderation_status = Property.ModerationStatus.APPROVED
    prop.save(update_fields=["moderation_status", "updated_at"])
    messages.success(request, f"'{prop.title}' approved and is now public.")
    return redirect(reverse("administration:pending_properties"))


@admin_required
@require_POST
@transaction.atomic
def reject_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    prop.moderation_status = Property.ModerationStatus.REJECTED
    prop.save(update_fields=["moderation_status", "updated_at"])
    messages.warning(request, f"'{prop.title}' rejected.")
    return redirect(reverse("administration:pending_properties"))