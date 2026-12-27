from django import forms
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.forms import (
    AdminPasswordChangeForm,
    PasswordChangeForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse_lazy

from portal.models import FacultyAssignment, SubjectOffering, User


class FacultyManagementForm(forms.Form):
    full_name = forms.CharField(label="Faculty name", max_length=150)
    username = forms.CharField(max_length=150)
    mobile_number = forms.CharField(label="Mobile number", max_length=20)
    standards = forms.MultipleChoiceField(
        label="Standards",
        choices=(),
        help_text=(
            "Selected standards apply across available mediums, streams and "
            "academic years."
        ),
        widget=forms.CheckboxSelectMultiple,
    )
    subjects = forms.MultipleChoiceField(
        label="Subjects",
        choices=(),
        widget=forms.CheckboxSelectMultiple,
    )
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput,
        required=False,
        help_text="Faculty must change this password after signing in.",
    )
    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput,
        required=False,
    )

    STANDARD_CHOICES = (
        ("9", "Standard 9"),
        ("10", "Standard 10"),
        ("11", "Standard 11"),
        ("12", "Standard 12"),
    )

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        self.fields["standards"].choices = self.STANDARD_CHOICES
        initial_standards = []
        initial_subjects = []
        if instance is not None:
            assignments = instance.teaching_assignments.select_related(
                "offering__class_group", "offering__subject"
            )
            initial_standards = sorted(
                {
                    str(assignment.offering.class_group.grade)
                    for assignment in assignments
                },
                key=int,
            )
            initial_subjects = sorted(
                {assignment.offering.subject.name for assignment in assignments}
            )
            self.initial.update(
                {
                    "full_name": instance.get_full_name(),
                    "username": instance.username,
                    "mobile_number": instance.mobile_number,
                    "standards": initial_standards,
                }
            )
        selected_standards = (
            self.data.getlist("standards")
            if self.is_bound
            else initial_standards
        )
        subject_names = (
            SubjectOffering.objects.filter(
                class_group__grade__in=selected_standards
            )
            .values_list("subject__name", flat=True)
            .distinct()
            .order_by("subject__name")
        )
        self.fields["subjects"].choices = [
            (name, name) for name in subject_names
        ]
        self.fields["subjects"].initial = initial_subjects
        self.fields["subjects"].widget.attrs["data-options-url"] = (
            str(reverse_lazy("faculty_subject_options"))
        )
        self.no_subject_offerings = not SubjectOffering.objects.exists()
        self.fields["password1"].required = instance is None
        self.fields["password2"].required = instance is None
        if instance is not None:
            self.fields["password1"].help_text = (
                "Leave blank to keep the current password. A new password "
                "requires a change at the next sign-in."
            )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        users = User.objects.filter(username=username)
        if self.instance is not None:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise forms.ValidationError("This username is already in use.")
        return username

    def clean_mobile_number(self):
        mobile_number = self.cleaned_data["mobile_number"].strip()
        if not mobile_number:
            raise forms.ValidationError("Enter the faculty member's mobile number.")
        return mobile_number

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 or password2:
            if password1 != password2:
                self.add_error("password2", "The passwords do not match.")
            elif password1:
                candidate = self.instance or User()
                candidate.username = cleaned_data.get("username", "")
                name_parts = cleaned_data.get("full_name", "").strip().split()
                candidate.first_name = name_parts[0] if name_parts else ""
                candidate.last_name = " ".join(name_parts[1:])
                try:
                    validate_password(password1, user=candidate)
                except ValidationError as error:
                    self.add_error("password1", error)

        standards = cleaned_data.get("standards")
        subjects = cleaned_data.get("subjects")
        if standards and subjects:
            matching_offerings = SubjectOffering.objects.filter(
                class_group__grade__in=standards,
                subject__name__in=subjects,
            )
            if not matching_offerings.exists():
                self.add_error(
                    "subjects",
                    "Choose a subject offered in at least one selected standard.",
                )
        return cleaned_data

    def save(self):
        full_name = self.cleaned_data["full_name"].strip().split()
        first_name = full_name[0]
        last_name = " ".join(full_name[1:])
        selected_offerings = SubjectOffering.objects.filter(
            class_group__grade__in=self.cleaned_data["standards"],
            subject__name__in=self.cleaned_data["subjects"],
        ).distinct()

        with transaction.atomic():
            user = self.instance or User()
            user.username = self.cleaned_data["username"]
            user.first_name = first_name
            user.last_name = last_name
            user.mobile_number = self.cleaned_data["mobile_number"]
            if self.instance is None:
                user.role = User.Role.FACULTY
                user.is_active = True
                user.is_staff = False
                user.is_superuser = False
            password = self.cleaned_data.get("password1")
            if password:
                user.set_password(password)
                user.must_change_password = True
            user.save()

            FacultyAssignment.objects.filter(faculty=user).delete()
            FacultyAssignment.objects.bulk_create(
                [
                    FacultyAssignment(faculty=user, offering=offering)
                    for offering in selected_offerings
                ]
            )
        return user


class FacultyCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.FACULTY
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.must_change_password = True
        if commit:
            user.save()
        return user


class FacultyPasswordChangeForm(PasswordChangeForm):
    def save(self, commit=True):
        user = super().save(commit=commit)
        user.must_change_password = False
        if commit:
            user.save(update_fields=["password", "must_change_password"])
        return user


class FacultyAdminPasswordChangeForm(AdminPasswordChangeForm):
    def save(self, commit=True):
        user = super().save(commit=commit)
        user.must_change_password = not user.is_superuser
        if commit:
            user.save(update_fields=["password", "must_change_password"])
        return user
