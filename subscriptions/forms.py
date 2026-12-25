from django import forms

from .models import SubscriptionPlan


class SubscriptionPlanForm(forms.ModelForm):
    class Meta:
        model = SubscriptionPlan
        fields = ["name", "duration_days", "price_kes", "max_listings", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class SubscriptionCheckoutForm(forms.Form):
    plan_id = forms.IntegerField(widget=forms.HiddenInput)
    phone = forms.CharField(
        max_length=15,
        label="M-Pesa phone number",
        widget=forms.TextInput(attrs={"placeholder": "07XXXXXXXX", "class": "form-control"}),
    )

    def clean_phone(self):
        import re
        phone = re.sub(r"\s+", "", self.cleaned_data["phone"])
        if not re.match(r"^(?:0|\+?254)[17]\d{8}$", phone):
            raise forms.ValidationError("Enter a valid Kenyan mobile number.")
        return phone