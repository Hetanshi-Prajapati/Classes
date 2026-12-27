from decimal import Decimal

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class CoachingUserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields["role"] = User.Role.ADMIN
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        FACULTY = "faculty", "Faculty"
        ADMIN = "admin", "Administrator"

    role = models.CharField(max_length=12, choices=Role.choices, default=Role.FACULTY)
    mobile_number = models.CharField(max_length=20, blank=True)
    must_change_password = models.BooleanField(default=False)

    objects = CoachingUserManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["is_superuser"],
                condition=models.Q(is_superuser=True),
                name="one_coaching_owner",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_superuser=True, role="admin")
                    | models.Q(is_superuser=False, role="faculty")
                ),
                name="user_role_matches_owner_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_superuser=True, is_staff=True)
                    | models.Q(is_superuser=False, is_staff=False)
                ),
                name="owner_only_has_staff_access",
            ),
        ]

    @property
    def is_coaching_admin(self):
        return self.is_superuser

    def save(self, *args, **kwargs):
        self.role = self.Role.ADMIN if self.is_superuser else self.Role.FACULTY
        self.is_staff = self.is_superuser
        super().save(*args, **kwargs)


class AcademicYear(models.Model):
    name = models.CharField(max_length=30, unique=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-starts_on", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_current"],
                condition=models.Q(is_current=True),
                name="one_current_academic_year",
            )
        ]

    def clean(self):
        if self.starts_on and self.ends_on and self.starts_on >= self.ends_on:
            raise ValidationError({"ends_on": "End date must be after the start date."})

    def __str__(self):
        return self.name


class ClassGroup(models.Model):
    academic_year = models.ForeignKey(
        AcademicYear,
        on_delete=models.PROTECT,
        related_name="class_groups",
    )
    class Grade(models.IntegerChoices):
        NINE = 9, "Standard 9"
        TEN = 10, "Standard 10"
        ELEVEN = 11, "Standard 11"
        TWELVE = 12, "Standard 12"

    class Medium(models.TextChoices):
        GUJARATI = "gujarati", "Gujarati"
        ENGLISH = "english", "English"

    class Stream(models.TextChoices):
        GENERAL = "general", "General"
        SCIENCE = "science", "Science"
        COMMERCE = "commerce", "Commerce"

    grade = models.PositiveSmallIntegerField(choices=Grade.choices)
    medium = models.CharField(max_length=12, choices=Medium.choices)
    stream = models.CharField(
        max_length=12, choices=Stream.choices, default=Stream.GENERAL
    )
    section = models.CharField(max_length=12, default="A")

    class Meta:
        ordering = ["academic_year", "grade", "medium", "stream", "section"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "academic_year",
                    "grade",
                    "medium",
                    "stream",
                    "section",
                ],
                name="unique_class_group",
            )
        ]

    def clean(self):
        if self.grade in (self.Grade.NINE, self.Grade.TEN) and self.stream != self.Stream.GENERAL:
            raise ValidationError(
                {"stream": "Standards 9 and 10 use the general stream."}
            )

    def __str__(self):
        return (
            f"{self.academic_year} · {self.grade} · {self.get_medium_display()} · "
            f"{self.get_stream_display()} · {self.section}"
        )


class Subject(models.Model):
    name = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SubjectOffering(models.Model):
    class_group = models.ForeignKey(
        ClassGroup, on_delete=models.PROTECT, related_name="subject_offerings"
    )
    subject = models.ForeignKey(
        Subject, on_delete=models.PROTECT, related_name="offerings"
    )

    class Meta:
        ordering = ["class_group", "subject"]
        constraints = [
            models.UniqueConstraint(
                fields=["class_group", "subject"], name="unique_group_subject_offering"
            )
        ]

    def __str__(self):
        return f"{self.subject} · {self.class_group}"


class FacultyAssignment(models.Model):
    faculty = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="teaching_assignments"
    )
    offering = models.ForeignKey(
        SubjectOffering,
        on_delete=models.CASCADE,
        related_name="faculty_assignments",
    )

    class Meta:
        ordering = ["offering"]
        constraints = [
            models.UniqueConstraint(
                fields=["faculty", "offering"], name="unique_faculty_offering"
            )
        ]

    def clean(self):
        if self.faculty_id and not self.faculty.is_active:
            raise ValidationError({"faculty": "Approve the faculty account first."})
        if self.faculty_id and self.faculty.role != User.Role.FACULTY:
            raise ValidationError({"faculty": "Only faculty accounts can be assigned."})

    def __str__(self):
        return f"{self.offering} ({self.faculty.get_full_name() or self.faculty.username})"


class Student(models.Model):
    full_name = models.CharField(max_length=120)
    class_group = models.ForeignKey(
        ClassGroup, on_delete=models.PROTECT, related_name="students"
    )
    roll_number = models.CharField(max_length=20)
    guardian_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    guardian_phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    enrolled_on = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["class_group", "roll_number", "full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["class_group", "roll_number"], name="unique_roll_per_group"
            )
        ]

    def __str__(self):
        return f"{self.full_name} ({self.roll_number})"


class StudentPhone(models.Model):
    class Label(models.TextChoices):
        STUDENT = "student", "Student"
        GUARDIAN = "guardian", "Guardian"
        OTHER = "other", "Other"

    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="phone_numbers"
    )
    number = models.CharField(max_length=20)
    label = models.CharField(max_length=10, choices=Label.choices, default=Label.OTHER)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_primary", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "number"], name="unique_student_phone"
            )
        ]

    def __str__(self):
        return f"{self.get_label_display()}: {self.number}"


class StudentEnrollment(models.Model):
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="subject_enrollments"
    )
    offering = models.ForeignKey(
        SubjectOffering,
        on_delete=models.PROTECT,
        related_name="student_enrollments",
    )

    class Meta:
        ordering = ["offering__subject", "student__full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "offering"], name="unique_student_offering"
            )
        ]

    def clean(self):
        if self.student_id and self.offering_id:
            if self.student.class_group_id != self.offering.class_group_id:
                raise ValidationError(
                    {"offering": "The subject group must match the student's class."}
                )

    def __str__(self):
        return f"{self.student} · {self.offering.subject}"


class Assessment(models.Model):
    offering = models.ForeignKey(
        SubjectOffering,
        on_delete=models.PROTECT,
        related_name="assessments",
    )
    title = models.CharField(max_length=100)
    held_on = models.DateField()
    max_marks = models.DecimalField(
        max_digits=7, decimal_places=2, validators=[MinValueValidator(0.01)]
    )

    class Meta:
        ordering = ["-held_on", "title"]

    def __str__(self):
        return f"{self.title} · {self.offering.subject} ({self.held_on})"


class Mark(models.Model):
    assessment = models.ForeignKey(
        Assessment, on_delete=models.CASCADE, related_name="marks"
    )
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="marks")
    score = models.DecimalField(
        max_digits=7, decimal_places=2, validators=[MinValueValidator(0)]
    )

    class Meta:
        ordering = ["student__full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["assessment", "student"], name="unique_assessment_mark"
            )
        ]

    def clean(self):
        if self.assessment_id and self.student_id:
            if not StudentEnrollment.objects.filter(
                student=self.student, offering=self.assessment.offering
            ).exists():
                raise ValidationError(
                    {"student": "The student is not enrolled in this subject."}
                )
            if self.score is not None and self.score > self.assessment.max_marks:
                raise ValidationError(
                    {"score": "Score cannot exceed the assessment's maximum marks."}
                )


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"

    offering = models.ForeignKey(
        SubjectOffering,
        on_delete=models.PROTECT,
        related_name="attendance_records",
    )
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="attendance_records"
    )
    date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices)
    note = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ["-date", "student__full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["offering", "student", "date"], name="unique_daily_attendance"
            )
        ]

    def clean(self):
        if self.student_id and self.offering_id:
            if not StudentEnrollment.objects.filter(
                student=self.student, offering=self.offering
            ).exists():
                raise ValidationError(
                    {"student": "The student is not enrolled in this subject."}
                )


class FeePayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        UPI = "upi", "UPI"
        BANK = "bank", "Bank transfer"
        OTHER = "other", "Other"

    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="fee_payments"
    )
    academic_year = models.ForeignKey(
        AcademicYear, on_delete=models.PROTECT, related_name="fee_payments"
    )
    receipt_number = models.CharField(max_length=40)
    amount = models.DecimalField(
        max_digits=9, decimal_places=2, validators=[MinValueValidator(0.01)]
    )
    paid_on = models.DateField()
    method = models.CharField(max_length=8, choices=Method.choices, default=Method.CASH)
    note = models.CharField(max_length=240, blank=True)
    recorded_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-paid_on", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_year", "receipt_number"],
                name="unique_receipt_per_academic_year",
            )
        ]

    def __str__(self):
        return f"{self.receipt_number} · {self.student} · {self.amount}"


class BillingPeriod(models.Model):
    academic_year = models.ForeignKey(
        AcademicYear, on_delete=models.PROTECT, related_name="billing_periods"
    )
    name = models.CharField(max_length=60)
    starts_on = models.DateField()
    ends_on = models.DateField()
    due_on = models.DateField()

    class Meta:
        ordering = ["starts_on", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_year", "name"], name="unique_billing_period_name"
            )
        ]

    def clean(self):
        if self.starts_on and self.ends_on and self.starts_on > self.ends_on:
            raise ValidationError({"ends_on": "End date cannot be before start date."})

    def __str__(self):
        return f"{self.name} · {self.academic_year}"


class FeeStructure(models.Model):
    offering = models.ForeignKey(
        SubjectOffering, on_delete=models.PROTECT, related_name="fee_structures"
    )
    period = models.ForeignKey(
        BillingPeriod, on_delete=models.PROTECT, related_name="fee_structures"
    )
    amount = models.DecimalField(
        max_digits=9, decimal_places=2, validators=[MinValueValidator(0)]
    )

    class Meta:
        ordering = ["period", "offering"]
        constraints = [
            models.UniqueConstraint(
                fields=["offering", "period"], name="unique_offering_fee_period"
            )
        ]

    def clean(self):
        if (
            self.offering_id
            and self.period_id
            and self.offering.class_group.academic_year_id
            != self.period.academic_year_id
        ):
            raise ValidationError(
                {"period": "Fee period must belong to the offering's academic year."}
            )

    def __str__(self):
        return f"{self.offering} · {self.period}: {self.amount}"


class DiscountPolicy(models.Model):
    class Kind(models.TextChoices):
        FIXED = "fixed", "Fixed amount"
        PERCENT = "percent", "Percentage"

    class Timing(models.TextChoices):
        STANDARD = "standard", "Standard discount"
        EARLY = "early", "Early-payment offer"

    period = models.ForeignKey(
        BillingPeriod, on_delete=models.PROTECT, related_name="discount_policies"
    )
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    timing = models.CharField(
        max_length=10, choices=Timing.choices, default=Timing.STANDARD
    )
    value = models.DecimalField(
        max_digits=9, decimal_places=2, validators=[MinValueValidator(0.01)]
    )
    payment_deadline = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["period", "timing", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["period", "timing"], name="unique_period_discount_timing"
            )
        ]

    def clean(self):
        if self.kind == self.Kind.PERCENT and self.value and self.value > 100:
            raise ValidationError({"value": "A percentage discount cannot exceed 100."})
        if self.timing == self.Timing.EARLY and not self.payment_deadline:
            raise ValidationError(
                {"payment_deadline": "An early-payment offer needs a deadline."}
            )

    def __str__(self):
        return f"{self.name} · {self.period}"


class StudentFeeAdjustment(models.Model):
    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="fee_adjustments"
    )
    period = models.ForeignKey(
        BillingPeriod, on_delete=models.PROTECT, related_name="student_adjustments"
    )
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    reason = models.CharField(max_length=240)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if (
            self.student_id
            and self.period_id
            and self.student.class_group.academic_year_id
            != self.period.academic_year_id
        ):
            raise ValidationError(
                {"period": "Adjustment period must match the student's academic year."}
            )

    def __str__(self):
        return f"{self.student} · {self.period} · {self.amount}"


class Invoice(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        PARTIAL = "partial", "Partially paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        VOID = "void", "Voided"

    number = models.CharField(max_length=40, unique=True)
    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="invoices"
    )
    period = models.ForeignKey(
        BillingPeriod, on_delete=models.PROTECT, related_name="invoices"
    )
    issued_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    standard_discount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    adjustment_total = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    early_discount_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    early_discount_deadline = models.DateField(null=True, blank=True)
    early_discount_applied = models.BooleanField(default=False)
    total_due = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ISSUED
    )

    class Meta:
        ordering = ["-issued_on", "student__full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "period"], name="unique_student_period_invoice"
            )
        ]

    @property
    def amount_paid(self):
        return self.allocations.aggregate(total=Sum("amount"))["total"] or Decimal("0")

    @property
    def balance(self):
        return max(self.total_due - self.amount_paid, Decimal("0"))

    @property
    def current_status(self):
        if (
            self.status not in (self.Status.PAID, self.Status.VOID)
            and self.balance > 0
            and self.due_on < timezone.localdate()
        ):
            return self.Status.OVERDUE
        return self.status

    def clean(self):
        if (
            self.student_id
            and self.period_id
            and self.student.class_group.academic_year_id
            != self.period.academic_year_id
        ):
            raise ValidationError(
                {"period": "Invoice period must match the student's academic year."}
            )

    def __str__(self):
        return f"{self.number} · {self.student}"


class InvoiceLine(models.Model):
    class Kind(models.TextChoices):
        SUBJECT = "subject", "Subject fee"
        DISCOUNT = "discount", "Discount"
        ADJUSTMENT = "adjustment", "Individual adjustment"

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="lines"
    )
    offering = models.ForeignKey(
        SubjectOffering,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoice_lines",
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    description = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=9, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.description} · {self.amount}"


class PaymentAllocation(models.Model):
    payment = models.ForeignKey(
        FeePayment, on_delete=models.PROTECT, related_name="allocations"
    )
    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="allocations"
    )
    amount = models.DecimalField(
        max_digits=9, decimal_places=2, validators=[MinValueValidator(0.01)]
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["payment", "invoice"], name="unique_payment_invoice_allocation"
            )
        ]

    def clean(self):
        if self.payment_id and self.invoice_id:
            if self.payment.student_id != self.invoice.student_id:
                raise ValidationError(
                    {"invoice": "Payment and invoice must belong to the same student."}
                )
            if self.invoice.status == Invoice.Status.VOID:
                raise ValidationError({"invoice": "A voided invoice cannot be paid."})
            previous_allocations = PaymentAllocation.objects.filter(
                payment_id=self.payment_id
            )
            if self.pk:
                previous_allocations = previous_allocations.exclude(pk=self.pk)
            already_allocated = previous_allocations.aggregate(
                total=Sum("amount")
            )["total"] or Decimal("0")
            if already_allocated + self.amount > self.payment.amount:
                raise ValidationError(
                    {"amount": "Allocations cannot exceed the payment amount."}
                )
            invoice_allocations = PaymentAllocation.objects.filter(
                invoice_id=self.invoice_id
            )
            if self.pk:
                invoice_allocations = invoice_allocations.exclude(pk=self.pk)
            invoice_paid = invoice_allocations.aggregate(total=Sum("amount"))[
                "total"
            ] or Decimal("0")
            if invoice_paid + self.amount > self.invoice.total_due:
                raise ValidationError(
                    {"amount": "Allocations cannot exceed the invoice balance."}
                )
