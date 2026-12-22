from accounts.models import OwnerVerification, User
from inquiries.models import Inquiry
from properties.models import Property


def admin_notifications(request):
    """Expose high-priority notification count to every admin template."""
    if not request.user.is_authenticated:
        return {"admin_unread_notifications": 0}

    is_admin = request.user.is_superuser or request.user.role == User.Role.ADMIN
    if not is_admin:
        return {"admin_unread_notifications": 0}

    count = 0
    count += OwnerVerification.objects.filter(
        status=OwnerVerification.Status.PENDING
    ).count()
    count += Property.objects.filter(
        moderation_status=Property.ModerationStatus.PENDING
    ).count()
    count += Inquiry.objects.filter(status=Inquiry.Status.NEW).count()

    return {"admin_unread_notifications": count}