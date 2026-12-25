from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from payments.models import MpesaTransaction

from .forms import SubscriptionCheckoutForm
from .models import SubscriptionPlan, UserSubscription


def _owner_required(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    if request.user.role != User.Role.OWNER:
        messages.error(request, "Only House Owners can subscribe to plans.")
        return redirect(reverse("dashboard:home"))
    return None


def can_subscribe(user, plan):
    """
    Returns (allowed: bool, reason: str).

    Rules:
    - If the owner has an active subscription:
        - same plan → blocked ("already active")
        - lower/equal price → blocked ("cannot downgrade")
        - higher price → allowed (upgrade)
    - No active subscription → allowed.
    """
    current = user.current_subscription()
    if not current:
        return True, ""

    if current.plan_id == plan.id:
        return False, (
            f"You already have the '{current.plan.name}' plan active until "
            f"{current.end_date:%Y-%m-%d}. You can't pay for the same plan again."
        )

    current_price = getattr(current.plan, "price_kes", 0) or 0
    plan_price = getattr(plan, "price_kes", 0) or 0

    if plan_price <= current_price:
        return False, (
            f"Your current plan ('{current.plan.name}') is equal or higher. "
            f"Downgrades are not allowed — pick a higher-tier plan to upgrade."
        )

    return True, ""


def plan_list(request):
    """Public plan list. Owners see their current plan and per-plan actions."""
    plans = SubscriptionPlan.objects.filter(is_active=True).order_by("price_kes")
    current = None
    statuses = {}
    if request.user.is_authenticated and request.user.role == User.Role.OWNER:
        current = request.user.current_subscription()
        for plan in plans:
            allowed, reason = can_subscribe(request.user, plan)
            statuses[plan.id] = {"allowed": allowed, "reason": reason}

    return render(
        request,
        "subscriptions/plan_list.html",
        {"plans": plans, "current": current, "statuses": statuses},
    )


def plan_detail(request, slug):
    plan = get_object_or_404(SubscriptionPlan, slug=slug, is_active=True)
    allowed, reason = True, ""
    if request.user.is_authenticated and request.user.role == User.Role.OWNER:
        allowed, reason = can_subscribe(request.user, plan)

    return render(
        request,
        "subscriptions/plan_detail.html",
        {"plan": plan, "allowed": allowed, "reason": reason},
    )


@login_required
def checkout(request, plan_id):
    guard = _owner_required(request)
    if guard:
        return guard

    plan = get_object_or_404(SubscriptionPlan, pk=plan_id, is_active=True)

    allowed, reason = can_subscribe(request.user, plan)
    if not allowed:
        messages.warning(request, reason)
        return redirect(reverse("subscriptions:plan_list"))

    if request.method == "POST":
        form = SubscriptionCheckoutForm(request.POST)
        form.fields["plan_id"].initial = plan.pk
        if form.is_valid():
            MpesaTransaction.objects.create(
                user=request.user,
                payment_type=MpesaTransaction.PaymentType.SUBSCRIPTION,
                plan=plan,
                phone_number=form.cleaned_data["phone"],
                amount_kes=plan.price_kes,
                status=MpesaTransaction.Status.PENDING,
            )
            messages.success(
                request,
                "Payment initiated. Enter the M-Pesa PIN on your phone. "
                "Your plan activates automatically once payment confirms.",
            )
            return redirect(reverse("subscriptions:history"))
    else:
        form = SubscriptionCheckoutForm(
            initial={"plan_id": plan.pk, "phone": request.user.phone}
        )

    return render(
        request,
        "subscriptions/checkout.html",
        {"plan": plan, "form": form},
    )


@login_required
def history(request):
    guard = _owner_required(request)
    if guard:
        return guard

    subs = (
        UserSubscription.objects.filter(user=request.user)
        .select_related("plan")
        .order_by("-end_date")
    )
    txns = (
        MpesaTransaction.objects.filter(
            user=request.user,
            payment_type=MpesaTransaction.PaymentType.SUBSCRIPTION,
        )
        .select_related("plan")
        .order_by("-created_at")[:20]
    )
    return render(
        request,
        "subscriptions/history.html",
        {"subscriptions": subs, "transactions": txns},
    )