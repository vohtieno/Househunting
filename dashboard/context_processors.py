from accounts.models import OwnerVerification, User
from inquiries.models import Inquiry
from properties.models import Property


def owner_context(request):
    """Make owner flags available to every template (admin + owner)."""
    if not request.user.is_authenticated:
        return {
            "is_verified": False,
            "owner_unread_notifications": 0,
        }

    if request.user.role != User.Role.OWNER:
        return {
            "is_verified": False,
            "owner_unread_notifications": 0,
        }

    verification = OwnerVerification.objects.filter(user=request.user).first()
    is_verified = bool(
        request.user.is_document_verified
        or (verification and verification.status == OwnerVerification.Status.VERIFIED)
    )

    count = 0
    count += Property.objects.filter(
        owner=request.user,
        moderation_status=Property.ModerationStatus.REJECTED,
    ).count()
    count += Inquiry.objects.filter(
        property__owner=request.user,
        status=Inquiry.Status.NEW,
    ).count()

    return {
        "is_verified": is_verified,
        "owner_unread_notifications": count,
    }