import re

from django import forms
from django.contrib.auth.password_validation import validate_password

from .models import OwnerVerification, User

PHONE_RE = re.compile(r"^(?:0|\+?254)[17]\d{8}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
ALLOWED_DOC_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")
MAX_DOC_SIZE = 10 * 1024 * 1024  # 10 MB


class RegisterForm(forms.Form):
    ROLE_CHOICES = [
        ("TENANT", "Tenant"),
        (User.Role.CUSTOMER, "Customer"),
        (User.Role.OWNER, "Owner"),
    ]

    role = forms.ChoiceField(choices=ROLE_CHOICES)
    username = forms.CharField(max_length=30)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    preferred_location = forms.CharField(max_length=100, required=False)
    budget = forms.DecimalField(
        max_digits=12, decimal_places=2, min_value=100, required=False
    )
    password = forms.CharField(widget=forms.PasswordInput)
    confirm_password = forms.CharField(widget=forms.PasswordInput)

    # Owner onboarding fields
    payment_method = forms.ChoiceField(
        choices=[("", "—"), *User.PaymentMethod.choices], required=False
    )
    payment_number = forms.CharField(max_length=30, required=False)
    payment_account_name = forms.CharField(max_length=120, required=False)
    uses_agent = forms.BooleanField(required=False)
    agent_name = forms.CharField(max_length=120, required=False)
    agent_phone = forms.CharField(max_length=20, required=False)

    def clean_role(self):
        role = (self.cleaned_data.get("role") or "").strip().upper()
        if role == "TENANT":
            return User.Role.CUSTOMER
        if role == User.Role.OWNER:
            return User.Role.OWNER
        return User.Role.CUSTOMER

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if not USERNAME_RE.match(username):
            raise forms.ValidationError(
                "Use 3-30 letters, numbers, dots, underscores, or hyphens."
            )
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Email is already registered.")
        return email

    def clean_phone(self):
        phone = re.sub(r"\s+", "", self.cleaned_data["phone"].strip())
        if not PHONE_RE.match(phone):
            raise forms.ValidationError("Enter a valid Kenyan mobile number.")
        return phone

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            self.add_error("confirm_password", "Passwords do not match.")

        if password:
            candidate_user = User(
                username=cleaned_data.get("username", ""),
                email=cleaned_data.get("email", ""),
            )
            validate_password(password, user=candidate_user)

        if cleaned_data.get("role") == User.Role.OWNER:
            if not cleaned_data.get("payment_method"):
                self.add_error("payment_method", "Choose Paybill or Till.")
            if not (cleaned_data.get("payment_number") or "").strip():
                self.add_error("payment_number", "Enter the paybill/till number.")
            if not (cleaned_data.get("payment_account_name") or "").strip():
                self.add_error("payment_account_name", "Enter the account name.")
            if cleaned_data.get("uses_agent"):
                if not (cleaned_data.get("agent_name") or "").strip():
                    self.add_error("agent_name", "Enter the agent's name.")
                agent_phone = re.sub(
                    r"\s+", "", (cleaned_data.get("agent_phone") or "").strip()
                )
                if not PHONE_RE.match(agent_phone):
                    self.add_error("agent_phone", "Enter a valid Kenyan phone number.")
                cleaned_data["agent_phone"] = agent_phone

        return cleaned_data


class VerifyEmailForm(forms.Form):
    code = forms.CharField(max_length=6, min_length=6)


class LoginForm(forms.Form):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)


class OwnerVerificationForm(forms.ModelForm):
    class Meta:
        model = OwnerVerification
        fields = [
            "national_id",
            "chief_phone",
            "property_address",
            "title_deed_document",
            "house_document",
        ]

    def clean_national_id(self):
        nid = self.cleaned_data["national_id"].strip()
        if not nid.isdigit() or not (6 <= len(nid) <= 10):
            raise forms.ValidationError("Enter a valid National ID number.")
        return nid

    def clean_chief_phone(self):
        phone = re.sub(r"\s+", "", self.cleaned_data["chief_phone"].strip())
        if not PHONE_RE.match(phone):
            raise forms.ValidationError(
                "Enter a valid Kenyan phone number for the area Chief."
            )
        return phone

    def _validate_upload(self, uploaded_file, label):
        if not uploaded_file:
            raise forms.ValidationError(f"{label} is required.")
        filename = uploaded_file.name.lower()
        if not filename.endswith(ALLOWED_DOC_EXTENSIONS):
            raise forms.ValidationError("Upload a PDF, JPG, or PNG file.")
        if uploaded_file.size > MAX_DOC_SIZE:
            raise forms.ValidationError("File size must be under 10 MB.")
        return uploaded_file

    def clean_title_deed_document(self):
        return self._validate_upload(
            self.cleaned_data.get("title_deed_document"),
            "Title Deed / Official Land Search",
        )

    def clean_house_document(self):
        return self._validate_upload(
            self.cleaned_data.get("house_document"),
            "House Ownership / Building / Utility Document",
        )