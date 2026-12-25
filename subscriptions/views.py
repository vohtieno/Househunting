from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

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


def plan_list(request):
    """Public listing of active subscription plans."""
    plans = SubscriptionPlan.objects.filter(is_active=True).order_by("price_kes")
    current = None
    if request.user.is_authenticated and request.user.role == User.Role.OWNER:
        current = request.user.current_subscription()
    return render(
        request,
        "subscriptions/plan_list.html",
        {"plans": plans, "current": current},
    )


def plan_detail(request, slug):
    plan = get_object_or_404(SubscriptionPlan, slug=slug, is_active=True)
    return render(request, "subscriptions/plan_detail.html", {"plan": plan})


@login_required
def checkout(request, plan_id):
    guard = _owner_required(request)
    if guard:
        return guard

    plan = get_object_or_404(SubscriptionPlan, pk=plan_id, is_active=True)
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
                "Payment initiated. Enter the M-Pesa PIN on your phone to complete. "
                "Your plan activates automatically once payment confirms.",
            )
            return redirect(reverse("subscriptions:history"))
    else:
        form = SubscriptionCheckoutForm(initial={"plan_id": plan.pk, "phone": request.user.phone})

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