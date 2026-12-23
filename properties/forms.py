from django import forms
from django.forms import inlineformset_factory

from .models import Property, PropertyImage


class PropertyForm(forms.ModelForm):
    class Meta:
        model = Property
        fields = [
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
            "amenities": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. Water, WiFi, Parking"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "form-control")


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