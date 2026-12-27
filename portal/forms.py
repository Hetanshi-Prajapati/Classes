from django import forms
from django.urls import reverse_lazy
from django.utils import timezone

from .models import (
    Assessment,
    Attendance,
    BillingPeriod,
    ClassGroup,
    FacultyAssignment,
    FeePayment,
    Invoice,
    Mark,
    Student,
    StudentEnrollment,
    StudentPhone,
    SubjectOffering,
    User,
)


class BootstrapFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxSelectMultiple):
                continue
            css_class = (
                "form-select"
                if isinstance(field.widget, (forms.Select, forms.SelectMultiple))
                else "form-control"
            )
            field.widget.attrs["class"] = (
                f"{field.widget.attrs.get('class', '')} {css_class}".strip()
            )


class BootstrapModelForm(BootstrapFormMixin, forms.ModelForm):
    pass


class BootstrapForm(BootstrapFormMixin, forms.Form):
    pass


class StudentForm(BootstrapModelForm):
    mobile_numbers = forms.CharField(
        label="Mobile numbers",
        help_text="Enter at least one number, one per line.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    offerings = forms.ModelMultipleChoiceField(
        queryset=SubjectOffering.objects.none(),
        required=False,
        label="Subjects",
        help_text="Select a class group to load its available subjects.",
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Student
        fields = (
            "full_name",
            "class_group",
            "roll_number",
            "guardian_name",
            "address",
            "enrolled_on",
            "is_active",
        )
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "enrolled_on": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        self.no_class_groups = not ClassGroup.objects.exists()
        if not user.is_coaching_admin:
            self.fields.pop("class_group")
            self.fields.pop("offerings")
            self.fields.pop("is_active")
        else:
            offering_options = SubjectOffering.objects.select_related(
                "class_group", "subject"
            )

            self.fields["class_group"].queryset = ClassGroup.objects.all()
            selected_group_id = None
            if self.is_bound:
                selected_group_id = self.data.get("class_group")
            elif self.instance.pk:
                selected_group_id = self.instance.class_group_id
            try:
                selected_group_id = int(selected_group_id)
            except (TypeError, ValueError):
                selected_group_id = None
            if selected_group_id:
                offering_options = offering_options.filter(
                    class_group_id=selected_group_id
                )
            else:
                offering_options = offering_options.none()
            self.fields["offerings"].queryset = offering_options
            self.fields["offerings"].widget.attrs["data-options-url"] = str(
                reverse_lazy("student_subject_options")
            )

        if self.instance.pk:
            if user.is_coaching_admin:
                existing = self.instance.subject_enrollments.all()
                self.initial["offerings"] = existing.values_list(
                    "offering_id", flat=True
                )
            phone_numbers = list(
                self.instance.phone_numbers.values_list("number", flat=True)
            )
            if not phone_numbers:
                phone_numbers = [
                    number
                    for number in (
                        self.instance.phone,
                        self.instance.guardian_phone,
                    )
                    if number
                ]
            self.initial["mobile_numbers"] = "\n".join(
                dict.fromkeys(phone_numbers)
            )

    def clean_mobile_numbers(self):
        numbers = list(
            dict.fromkeys(
                line.strip()
                for line in self.cleaned_data["mobile_numbers"].splitlines()
                if line.strip()
            )
        )
        if not numbers:
            raise forms.ValidationError("Enter at least one mobile number.")
        if any(len(number) > 20 for number in numbers):
            raise forms.ValidationError("Each mobile number must be at most 20 characters.")
        return numbers

    def clean(self):
        cleaned_data = super().clean()
        class_group = cleaned_data.get("class_group")
        offerings = cleaned_data.get("offerings")
        if class_group and offerings:
            if any(item.class_group_id != class_group.id for item in offerings):
                self.add_error("offerings", "Choose subjects from the student's class.")
        return cleaned_data

    def save_enrollments(self, user: User):
        if not user.is_coaching_admin:
            return
        selected_ids = set(
            self.cleaned_data["offerings"].values_list("id", flat=True)
        )
        existing = StudentEnrollment.objects.filter(student=self.instance)
        existing.exclude(offering_id__in=selected_ids).delete()
        for offering_id in selected_ids:
            StudentEnrollment.objects.get_or_create(
                student=self.instance, offering_id=offering_id
            )

    def save_mobile_numbers(self):
        numbers = self.cleaned_data["mobile_numbers"]
        self.instance.phone_numbers.exclude(number__in=numbers).delete()
        existing = set(
            self.instance.phone_numbers.values_list("number", flat=True)
        )
        StudentPhone.objects.bulk_create(
            [
                StudentPhone(
                    student=self.instance,
                    number=number,
                    label=(
                        StudentPhone.Label.STUDENT
                        if index == 0
                        else StudentPhone.Label.GUARDIAN
                        if index == 1
                        else StudentPhone.Label.OTHER
                    ),
                    is_primary=index == 0,
                )
                for index, number in enumerate(numbers)
                if number not in existing
            ]
        )
        for index, number in enumerate(numbers):
            self.instance.phone_numbers.filter(number=number).update(
                label=(
                    StudentPhone.Label.STUDENT
                    if index == 0
                    else StudentPhone.Label.GUARDIAN
                    if index == 1
                    else StudentPhone.Label.OTHER
                ),
                is_primary=index == 0,
            )
        self.instance.phone = numbers[0]
        self.instance.guardian_phone = numbers[1] if len(numbers) > 1 else ""
        self.instance.save(update_fields=["phone", "guardian_phone"])


class AssessmentForm(BootstrapModelForm):
    class Meta:
        model = Assessment
        fields = ("offering", "title", "held_on", "max_marks")
        widgets = {"held_on": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        offerings = SubjectOffering.objects.select_related("class_group", "subject")
        if not user.is_coaching_admin:
            offerings = offerings.filter(faculty_assignments__faculty=user)
        self.fields["offering"].queryset = offerings


class MarkForm(BootstrapModelForm):
    class Meta:
        model = Mark
        fields = ("assessment", "student", "score")

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        assessments = Assessment.objects.select_related(
            "offering__class_group", "offering__subject"
        )
        students = Student.objects.all()
        if not user.is_coaching_admin:
            assessments = assessments.filter(
                offering__faculty_assignments__faculty=user
            )
            students = students.filter(
                subject_enrollments__offering__faculty_assignments__faculty=user
            ).distinct()
        self.fields["assessment"].queryset = assessments
        self.fields["student"].queryset = students

    def clean(self):
        cleaned_data = super().clean()
        assessment = cleaned_data.get("assessment")
        student = cleaned_data.get("student")
        score = cleaned_data.get("score")
        if assessment and student:
            if not StudentEnrollment.objects.filter(
                student=student, offering=assessment.offering
            ).exists():
                self.add_error("student", "This student is not enrolled in that subject.")
            if score is not None and score > assessment.max_marks:
                self.add_error("score", "Score cannot exceed the maximum marks.")
        return cleaned_data


class AttendanceForm(BootstrapModelForm):
    class Meta:
        model = Attendance
        fields = ("offering", "student", "date", "status", "note")
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        offerings = SubjectOffering.objects.select_related("class_group", "subject")
        students = Student.objects.all()
        if not user.is_coaching_admin:
            offerings = offerings.filter(faculty_assignments__faculty=user)
            students = students.filter(
                subject_enrollments__offering__faculty_assignments__faculty=user
            ).distinct()
        self.fields["offering"].queryset = offerings
        self.fields["student"].queryset = students

    def clean(self):
        cleaned_data = super().clean()
        offering = cleaned_data.get("offering")
        student = cleaned_data.get("student")
        if offering and student and not StudentEnrollment.objects.filter(
            student=student, offering=offering
        ).exists():
            self.add_error("student", "This student is not enrolled in that subject.")
        return cleaned_data


class DailyAttendanceForm(BootstrapForm):
    offering = forms.ModelChoiceField(
        queryset=SubjectOffering.objects.none(),
        label="Class and subject",
    )
    date = forms.DateField(
        label="Attendance date",
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        offerings = SubjectOffering.objects.select_related(
            "class_group", "subject"
        )
        if not user.is_coaching_admin:
            offerings = offerings.filter(faculty_assignments__faculty=user)
        self.fields["offering"].queryset = offerings
        self.fields["date"].initial = today
        self.fields["date"].widget.attrs.update(
            {"min": today.isoformat(), "max": today.isoformat()}
        )

    def clean_date(self):
        attendance_date = self.cleaned_data["date"]
        if attendance_date != timezone.localdate():
            raise forms.ValidationError("Attendance can only be recorded for today.")
        return attendance_date


class FeePaymentForm(BootstrapModelForm):
    invoice = forms.ModelChoiceField(queryset=Invoice.objects.none(), required=False)

    class Meta:
        model = FeePayment
        fields = ("student", "receipt_number", "amount", "paid_on", "method", "note")
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, user: User, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["receipt_number"].help_text = (
            "Must be unique across the institute for this student's academic year."
        )
        students = Student.objects.filter(is_active=True)
        invoices = Invoice.objects.select_related("student", "period")
        if not user.is_coaching_admin:
            students = students.filter(
                subject_enrollments__offering__faculty_assignments__faculty=user
            ).distinct()
            invoices = invoices.filter(
                student__subject_enrollments__offering__faculty_assignments__faculty=user
            ).distinct()
        self.fields["student"].queryset = students
        self.fields["invoice"].queryset = invoices.filter(
            status__in=[Invoice.Status.ISSUED, Invoice.Status.PARTIAL, Invoice.Status.OVERDUE]
        )

    def clean(self):
        cleaned_data = super().clean()
        student = cleaned_data.get("student")
        invoice = cleaned_data.get("invoice")
        receipt_number = cleaned_data.get("receipt_number")
        if student and receipt_number:
            academic_year_id = (
                invoice.period.academic_year_id
                if invoice
                else student.class_group.academic_year_id
            )
            existing = FeePayment.objects.filter(
                academic_year_id=academic_year_id,
                receipt_number=receipt_number,
            )
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error(
                    "receipt_number",
                    "This receipt number is already used in this academic year.",
                )
        return cleaned_data


class InvoiceGenerationForm(BootstrapForm):
    student = forms.ModelChoiceField(queryset=Student.objects.none())
    period = forms.ModelChoiceField(queryset=BillingPeriod.objects.all())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = Student.objects.filter(is_active=True)
