from django import forms
from django.forms import inlineformset_factory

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
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name == "amenities":
                continue
            field.widget.attrs.setdefault("class", "form-control")
        if self.instance and self.instance.pk:
            self.fields["amenities"].initial = self.instance.amenity_codes()

    def clean_amenities(self):
        return ",".join(self.cleaned_data.get("amenities") or [])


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