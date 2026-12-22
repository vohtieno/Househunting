from django import forms

from .models import Announcement


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "message", "audience_role", "is_active"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "audience_role": forms.Select(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name == "is_active":
                continue
            field.widget.attrs.setdefault("class", "form-control")


class PlatformSettingsForm(forms.Form):
    """Session-backed placeholder for platform-wide toggles.

    Swap for a real PlatformSettings model later; the view already reads
    from `request.session["platform_settings"]` so the shape won't change.
    """

    site_name = forms.CharField(
        max_length=100,
        initial="Househunting",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    support_email = forms.EmailField(
        initial="support@househunting.local",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    support_phone = forms.CharField(
        max_length=30,
        required=False,
        initial="",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    allow_new_registrations = forms.BooleanField(required=False, initial=True)
    require_owner_verification = forms.BooleanField(required=False, initial=True)
    require_property_moderation = forms.BooleanField(required=False, initial=True)
    maintenance_mode = forms.BooleanField(required=False, initial=False)