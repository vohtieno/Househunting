from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from accounts.forms import OwnerVerificationForm
from accounts.models import OwnerVerification, User


@login_required
def home_view(request):
    user = request.user

    if user.role == User.Role.ADMIN or user.is_superuser:
        return redirect(reverse("administration:dashboard"))

    if user.role == User.Role.OWNER:
        verification = OwnerVerification.objects.filter(user=user).first()
        is_verified = bool(
            user.is_document_verified
            or (verification and verification.status == OwnerVerification.Status.VERIFIED)
        )

        if request.method == "POST":
            form = OwnerVerificationForm(request.POST, request.FILES, instance=verification)
            if form.is_valid():
                record = form.save(commit=False)
                record.user = user
                record.status = OwnerVerification.Status.PENDING
                record.save()

                if user.is_document_verified:
                    user.is_document_verified = False
                    user.save(update_fields=["is_document_verified"])

                messages.success(
                    request,
                    "Verification details submitted. An administrator will review your documents.",
                )
                return redirect(reverse("dashboard:home"))
        else:
            form = OwnerVerificationForm(instance=verification)

        return render(
            request,
            "dashboard/owner_dashboard.html",
            {
                "is_verified": is_verified,
                "verification": verification,
                "verification_form": form,
                "properties": [],
            },
        )

    return render(
        request,
        "dashboard/home.html",
        {
            "role_label": "Tenant",
        },
    )