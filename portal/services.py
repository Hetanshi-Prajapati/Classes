from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    DiscountPolicy,
    FeeStructure,
    FeePayment,
    Invoice,
    InvoiceLine,
    PaymentAllocation,
    StudentFeeAdjustment,
)

CENT = Decimal("0.01")


def _discount_amount(policy, base_amount):
    if not policy:
        return Decimal("0.00")
    if policy.kind == DiscountPolicy.Kind.PERCENT:
        amount = (base_amount * policy.value / Decimal("100")).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
    else:
        amount = policy.value
    return min(amount, base_amount)


@transaction.atomic
def create_invoice(student, period):
    if student.class_group.academic_year_id != period.academic_year_id:
        raise ValidationError(
            "The billing period must match the student's academic year."
        )
    if Invoice.objects.filter(student=student, period=period).exists():
        raise ValidationError("An invoice already exists for this student and period.")

    enrollments = student.subject_enrollments.select_related(
        "offering__subject", "offering__class_group"
    )
    if not enrollments.exists():
        raise ValidationError("This student has no subject enrolments to invoice.")

    fee_structures = {
        item.offering_id: item
        for item in FeeStructure.objects.filter(
            period=period,
            offering__in=enrollments.values("offering_id"),
        ).select_related("offering__subject")
    }
    missing = [
        enrollment.offering.subject.name
        for enrollment in enrollments
        if enrollment.offering_id not in fee_structures
    ]
    if missing:
        raise ValidationError(
            "Configure a fee for every enrolled subject before generating an invoice: "
            + ", ".join(sorted(set(missing)))
        )

    lines = [
        (
            enrollment.offering,
            enrollment.offering.subject.name,
            fee_structures[enrollment.offering_id].amount,
        )
        for enrollment in enrollments
    ]
    subtotal = sum((amount for _, _, amount in lines), Decimal("0.00"))

    policies = {
        policy.timing: policy
        for policy in DiscountPolicy.objects.filter(period=period, is_active=True)
    }
    standard_discount = _discount_amount(
        policies.get(DiscountPolicy.Timing.STANDARD), subtotal
    )
    adjustments = list(
        StudentFeeAdjustment.objects.filter(student=student, period=period)
    )
    adjustment_total = sum(
        (adjustment.amount for adjustment in adjustments), Decimal("0.00")
    )
    total_due = subtotal - standard_discount + adjustment_total
    if total_due < 0:
        raise ValidationError("Discounts and adjustments cannot make the invoice negative.")

    early_policy = policies.get(DiscountPolicy.Timing.EARLY)
    early_base = max(subtotal - standard_discount, Decimal("0.00"))
    early_discount = _discount_amount(early_policy, early_base)
    year_tag = "".join(
        character for character in period.academic_year.name.upper() if character.isalnum()
    )[-8:]
    invoice = Invoice.objects.create(
        number=f"INV-{year_tag}-{uuid4().hex[:8].upper()}",
        student=student,
        period=period,
        due_on=period.due_on,
        subtotal=subtotal,
        standard_discount=standard_discount,
        adjustment_total=adjustment_total,
        early_discount_amount=early_discount,
        early_discount_deadline=early_policy.payment_deadline if early_policy else None,
        total_due=total_due,
    )

    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                invoice=invoice,
                offering=offering,
                kind=InvoiceLine.Kind.SUBJECT,
                description=subject_name,
                amount=amount,
            )
            for offering, subject_name, amount in lines
        ]
    )
    if standard_discount:
        InvoiceLine.objects.create(
            invoice=invoice,
            kind=InvoiceLine.Kind.DISCOUNT,
            description=policies[DiscountPolicy.Timing.STANDARD].name,
            amount=-standard_discount,
        )
    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                invoice=invoice,
                kind=InvoiceLine.Kind.ADJUSTMENT,
                description=adjustment.reason,
                amount=adjustment.amount,
            )
            for adjustment in adjustments
        ]
    )
    return invoice


@transaction.atomic
def record_fee_payment(
    *,
    user,
    student,
    invoice=None,
    receipt_number,
    amount,
    paid_on,
    method,
    note="",
):
    receipt_number = receipt_number.strip()
    if not receipt_number:
        raise ValidationError("Receipt number is required.")

    if not user.is_coaching_admin and not student.subject_enrollments.filter(
        offering__faculty_assignments__faculty=user
    ).exists():
        raise ValidationError("You cannot record payment for this student.")

    amount = Decimal(amount).quantize(CENT)
    if amount <= 0:
        raise ValidationError("Payment amount must be greater than zero.")

    if invoice:
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if invoice.student_id != student.pk:
            raise ValidationError("Invoice and student must match.")
        if invoice.status == Invoice.Status.VOID:
            raise ValidationError("A voided invoice cannot receive payments.")
        if amount > invoice.balance:
            raise ValidationError("Payment cannot exceed the remaining invoice balance.")
        if (
            invoice.early_discount_amount
            and invoice.early_discount_deadline
            and paid_on <= invoice.early_discount_deadline
            and not invoice.early_discount_applied
        ):
            already_paid = invoice.amount_paid
            discounted_balance = max(
                invoice.total_due
                - invoice.early_discount_amount
                - already_paid,
                Decimal("0.00"),
            )
            if discounted_balance < amount < invoice.balance:
                raise ValidationError(
                    "Payment is above the early-payment discounted balance; pay the discounted balance or the full amount."
                )

    academic_year = (
        invoice.period.academic_year if invoice else student.class_group.academic_year
    )
    if FeePayment.objects.filter(
        academic_year=academic_year, receipt_number=receipt_number
    ).exists():
        raise ValidationError(
            "This receipt number is already used in this academic year."
        )
    try:
        with transaction.atomic():
            payment = FeePayment.objects.create(
                student=student,
                academic_year=academic_year,
                receipt_number=receipt_number,
                amount=amount,
                paid_on=paid_on,
                method=method,
                note=note,
                recorded_by=user,
            )
    except IntegrityError:
        if FeePayment.objects.filter(
            academic_year=academic_year, receipt_number=receipt_number
        ).exists():
            raise ValidationError(
                "This receipt number is already used in this academic year."
            )
        raise
    if not invoice:
        return payment

    PaymentAllocation.objects.create(payment=payment, invoice=invoice, amount=amount)

    paid_total = invoice.amount_paid
    if (
        not invoice.early_discount_applied
        and invoice.early_discount_amount
        and invoice.early_discount_deadline
        and paid_on <= invoice.early_discount_deadline
        and paid_total >= invoice.total_due - invoice.early_discount_amount
        and paid_total < invoice.total_due
    ):
        invoice.total_due -= invoice.early_discount_amount
        invoice.early_discount_applied = True

    if paid_total >= invoice.total_due:
        invoice.status = Invoice.Status.PAID
    elif paid_total:
        invoice.status = Invoice.Status.PARTIAL
    elif invoice.due_on < timezone.localdate():
        invoice.status = Invoice.Status.OVERDUE
    invoice.save(update_fields=["total_due", "early_discount_applied", "status"])
    return payment
