from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import OwnerPropertyDoc, OwnerVerification, User

from .forms import PropertyForm, PropertyImageFormSet
from .models import Property


def _owner_is_verified(user):
    verification = OwnerVerification.objects.filter(user=user).first()
    return bool(
        user.is_document_verified
        or (verification and verification.status == OwnerVerification.Status.VERIFIED)
    )


def _owner_guard(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    if request.user.role != User.Role.OWNER:
        messages.error(request, "Only House Owner accounts can manage properties.")
        return redirect(reverse("dashboard:home"))
    if not _owner_is_verified(request.user):
        messages.warning(
            request,
            "Please complete owner verification before managing properties.",
        )
        return redirect(reverse("dashboard:home"))
    return None


def _active_properties(user):
    return Property.objects.filter(
        owner=user,
        moderation_status__in=[
            Property.ModerationStatus.PENDING,
            Property.ModerationStatus.APPROVED,
        ],
    )


def _sync_listing_locks(user):
    allowed = user.listing_limit()
    for idx, prop in enumerate(_active_properties(user).order_by("created_at")):
        should_lock = idx >= allowed
        if prop.is_locked != should_lock:
            prop.is_locked = should_lock
            prop.save(update_fields=["is_locked"])


@login_required
def add_property(request):
    guard = _owner_guard(request)
    if guard:
        return guard

    verified_docs = OwnerPropertyDoc.objects.filter(
        owner=request.user, is_verified=True
    )
    if not verified_docs.exists():
        messages.warning(
            request,
            "You need at least one verified property document before you can list a property.",
        )
        return redirect(reverse("dashboard:verify_start"))

    _sync_listing_locks(request.user)
    allowed = request.user.listing_limit()
    used = _active_properties(request.user).filter(is_locked=False).count()
    if used >= allowed:
        messages.warning(
            request,
            f"Your plan allows {allowed} active listing(s). "
            f"Upgrade your subscription to add more.",
        )
        return redirect(reverse("subscriptions:plan_list"))

    if request.method == "POST":
        form = PropertyForm(request.POST, owner=request.user)
        formset = PropertyImageFormSet(request.POST, request.FILES)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                prop = form.save(commit=False)
                prop.owner = request.user
                prop.moderation_status = Property.ModerationStatus.PENDING
                prop.save()
                formset.instance = prop
                formset.save()

            messages.success(
                request,
                "Property submitted for review. It will be listed once approved.",
            )
            return redirect(reverse("dashboard:listings"))
    else:
        form = PropertyForm(owner=request.user)
        formset = PropertyImageFormSet()

    return render(
        request,
        "dashboard/owner/property_form.html",
        {"form": form, "formset": formset, "is_edit": False},
    )


@login_required
def edit_property(request, pk):
    guard = _owner_guard(request)
    if guard:
        return guard

    prop = get_object_or_404(Property, pk=pk, owner=request.user)

    if request.method == "POST":
        form = PropertyForm(request.POST, owner=request.user, instance=prop)
        formset = PropertyImageFormSet(request.POST, request.FILES, instance=prop)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                prop = form.save(commit=False)
                prop.moderation_status = Property.ModerationStatus.PENDING
                prop.save()
                formset.save()

            messages.success(request, "Property updated and sent for re-review.")
            return redirect(reverse("dashboard:listings"))
    else:
        form = PropertyForm(owner=request.user, instance=prop)
        formset = PropertyImageFormSet(instance=prop)

    return render(
        request,
        "dashboard/owner/property_form.html",
        {"form": form, "formset": formset, "is_edit": True, "property": prop},
    )


@login_required
@require_POST
def delete_property(request, pk):
    guard = _owner_guard(request)
    if guard:
        return guard

    prop = get_object_or_404(Property, pk=pk, owner=request.user)
    title = prop.title
    prop.delete()
    messages.warning(request, f"'{title}' deleted.")
    return redirect(reverse("dashboard:listings"))


@login_required
def owner_property_detail(request, pk):
    guard = _owner_guard(request)
    if guard:
        return guard

    prop = get_object_or_404(
        Property.objects.select_related("owner", "property_doc")
        .prefetch_related("images"),
        pk=pk,
        owner=request.user,
    )
    return render(
        request,
        "dashboard/owner/property_detail.html",
        {"property": prop},
    )


def public_property_detail(request, pk):
    prop = get_object_or_404(
        Property.objects.select_related("owner", "property_doc")
        .prefetch_related("images"),
        pk=pk,
        moderation_status=Property.ModerationStatus.APPROVED,
        is_locked=False,
    )
    return render(
        request,
        "properties/property_detail.html",
        {"property": prop},
    )


def public_property_list(request):
    qs = (
        Property.objects.filter(
            moderation_status=Property.ModerationStatus.APPROVED,
            is_locked=False,
        )
        .select_related("owner")
        .prefetch_related("images")
        .order_by("-is_featured", "-created_at")
    )
    paginator = Paginator(qs, 12)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "properties/property_list.html",
        {"page_obj": page, "properties": page.object_list},
    )