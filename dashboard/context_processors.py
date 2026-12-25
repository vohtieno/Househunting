from accounts.models import User
from inquiries.models import Inquiry
from properties.models import Property


def owner_notifications(request):
    if not request.user.is_authenticated:
        return {"owner_unread_notifications": 0}
    if request.user.role != User.Role.OWNER:
        return {"owner_unread_notifications": 0}

    count = 0
    count += Property.objects.filter(
        owner=request.user,
        moderation_status=Property.ModerationStatus.REJECTED,
    ).count()
    count += Inquiry.objects.filter(
        property__owner=request.user,
        status=Inquiry.Status.NEW,
    ).count()
    return {"owner_unread_notifications": count}