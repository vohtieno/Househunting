from django import forms
from django.forms import inlineformset_factory

from accounts.models import OwnerPropertyDoc
from .models import AMENITY_CHOICES, Property, PropertyImage


class PropertyForm(forms.ModelForm):
    amenities = forms.MultipleChoiceField(
        choices=AMENITY_CHOICES,
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "amenity-checkboxes"}),
    )

    class Meta:
        model = Property
        fields = [
            "property_doc",
            "title",
            "description",
            "property_type",
            "county",
            "town_area",
            "rent_kes",
            "deposit_kes",
            "bedrooms",
            "bathrooms",
            "amenities",
            "availability",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        owner = kwargs.pop("owner", None)
        super().__init__(*args, **kwargs)

        if owner:
            self.fields["property_doc"].queryset = OwnerPropertyDoc.objects.filter(
                owner=owner, is_verified=True
            )
            self.fields["property_doc"].required = True
            self.fields["property_doc"].label = (
                "Which verified property is this listing for?"
            )

        for name, field in self.fields.items():
            if name == "amenities":
                continue
            field.widget.attrs.setdefault("class", "form-control")

        if self.instance and self.instance.pk:
            self.fields["amenities"].initial = self.instance.amenity_codes()

    def clean_amenities(self):
        return ",".join(self.cleaned_data.get("amenities") or [])

    def save(self, commit=True):
        instance = super().save(commit=False)
        doc = self.cleaned_data.get("property_doc")
        if doc:
            instance.title_deed_number = doc.title_deed_number
        if commit:
            instance.save()
        return instance


PropertyImageFormSet = inlineformset_factory(
    Property,
    PropertyImage,
    fields=("image", "is_primary"),
    extra=3,
    can_delete=True,
    widgets={
        "image": forms.ClearableFileInput(attrs={"class": "form-control"}),
    },
)