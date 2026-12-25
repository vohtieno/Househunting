from datetime import timedelta

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import MpesaTransaction


@receiver(post_save, sender=MpesaTransaction)
def activate_subscription_on_success(sender, instance, created, **kwargs):
    """When a SUBSCRIPTION transaction flips to COMPLETED, create a UserSubscription."""
    if instance.payment_type != MpesaTransaction.PaymentType.SUBSCRIPTION:
        return
    if instance.status != MpesaTransaction.Status.COMPLETED:
        return
    if not instance.plan_id:
        return

    from subscriptions.models import UserSubscription

    plan = instance.plan
    now = timezone.now()

    # Do not duplicate if this owner already has this plan valid
    already = UserSubscription.objects.filter(
        user=instance.user,
        plan=plan,
        is_active=True,
        end_date__gte=now,
    ).exists()
    if already:
        return

    start = now
    end = now + timedelta(days=plan.duration_days)
    UserSubscription.objects.create(
        user=instance.user,
        plan=plan,
        start_date=start,
        end_date=end,
        is_active=True,
    )