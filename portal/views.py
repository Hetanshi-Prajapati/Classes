from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from accounts.forms import FacultyManagementForm
from .forms import (
    AssessmentForm,
    DailyAttendanceForm,
    FeePaymentForm,
    InvoiceGenerationForm,
    MarkForm,
    StudentForm,
)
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
    SubjectOffering,
    User,
)
from .services import create_invoice, record_fee_payment
from django.utils import timezone


def _assignments_for(user):
    assignments = FacultyAssignment.objects.select_related(
        "offering__class_group", "offering__subject", "faculty"
    )
    if not user.is_coaching_admin:
        assignments = assignments.filter(faculty=user)
    return assignments


def _students_for(user):
    students = Student.objects.select_related("class_group")
    if not user.is_coaching_admin:
        students = students.filter(
            subject_enrollments__offering__faculty_assignments__faculty=user
        ).distinct()
    return students


def _require_admin(user):
    if not user.is_coaching_admin:
        raise PermissionDenied


def dashboard(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return render(request, "portal/home.html")
    if request.user.is_coaching_admin:
        return redirect("admin_dashboard")
    return redirect("faculty_dashboard")


@login_required
def admin_dashboard(request: HttpRequest) -> HttpResponse:
    if not request.user.is_coaching_admin:
        return redirect("faculty_dashboard")
    students = Student.objects.filter(is_active=True)
    payments = FeePayment.objects.all()
    invoices = Invoice.objects.exclude(status=Invoice.Status.VOID)
    context = {
        "student_count": students.count(),
        "faculty_count": User.objects.filter(role=User.Role.FACULTY).count(),
        "active_faculty_count": User.objects.filter(
            role=User.Role.FACULTY, is_active=True
        ).count(),
        "class_group_count": ClassGroup.objects.count(),
        "offering_count": SubjectOffering.objects.count(),
        "assessment_count": Assessment.objects.count(),
        "attendance_count": Attendance.objects.count(),
        "fees_total": payments.aggregate(total=Sum("amount"))["total"] or Decimal("0"),
        "outstanding_total": sum(
            (invoice.balance for invoice in invoices), Decimal("0")
        ),
        "recent_students": Student.objects.select_related("class_group")
        .order_by("-enrolled_on", "full_name")[:5],
        "recent_payments": payments.select_related("student")[:5],
    }
    return render(request, "portal/admin_dashboard.html", context)


@login_required
def faculty_list(request: HttpRequest) -> HttpResponse:
    _require_admin(request.user)
    faculty_members = User.objects.filter(
        role=User.Role.FACULTY
    ).prefetch_related(
        "teaching_assignments__offering__class_group",
        "teaching_assignments__offering__subject",
    )
    rows = []
    for faculty in faculty_members:
        assignments = list(faculty.teaching_assignments.all())
        standards = sorted(
            {
                assignment.offering.class_group.grade
                for assignment in assignments
            }
        )
        subjects = sorted(
            {assignment.offering.subject.name for assignment in assignments}
        )
        rows.append(
            {
                "name": faculty.get_full_name() or faculty.username,
                "username": faculty.username,
                "mobile_number": faculty.mobile_number or "—",
                "standards": ", ".join(str(grade) for grade in standards) or "—",
                "subjects": ", ".join(subjects) or "—",
                "status": "Active" if faculty.is_active else "Inactive",
                "edit_url": reverse("faculty_edit", args=[faculty.pk]),
                "delete_url": reverse("faculty_delete", args=[faculty.pk]),
            }
        )
    return render(
        request,
        "portal/faculty_list.html",
        {
            "faculty_members": rows,
            "title": "Manage faculty",
            "description": "Create faculty accounts and manage their teaching assignments.",
        },
    )


@login_required
def faculty_subject_options(request: HttpRequest) -> JsonResponse:
    _require_admin(request.user)
    selected_standards = request.GET.getlist("standards")
    valid_standards = {"9", "10", "11", "12"}
    if any(standard not in valid_standards for standard in selected_standards):
        return JsonResponse({"error": "Select valid standards."}, status=400)
    subject_names = (
        SubjectOffering.objects.filter(
            class_group__grade__in=selected_standards
        )
        .values_list("subject__name", flat=True)
        .distinct()
        .order_by("subject__name")
    )
    return JsonResponse({"subjects": list(subject_names)})


@login_required
def faculty_create(request: HttpRequest) -> HttpResponse:
    _require_admin(request.user)
    form_data = request.POST if request.method == "POST" else None
    form = FacultyManagementForm(form_data)
    if request.method == "POST" and form.is_valid():
        faculty = form.save()
        messages.success(
            request,
            f"Faculty account for {faculty.get_full_name()} was created.",
        )
        return redirect("faculty_list")
    return render(
        request,
        "portal/form.html",
        {
            "title": "Create faculty",
            "description": "Create a sign-in account and assign its standards and subjects.",
            "form": form,
            "submit_label": "Create faculty",
            "cancel_url": reverse("faculty_list"),
            "faculty_form": True,
        },
    )


@login_required
def faculty_edit(request: HttpRequest, faculty_id: int) -> HttpResponse:
    _require_admin(request.user)
    faculty = get_object_or_404(
        User,
        pk=faculty_id,
        role=User.Role.FACULTY,
    )
    form_data = request.POST if request.method == "POST" else None
    form = FacultyManagementForm(form_data, instance=faculty)
    if request.method == "POST" and form.is_valid():
        faculty = form.save()
        messages.success(
            request,
            f"Faculty account for {faculty.get_full_name()} was updated.",
        )
        return redirect("faculty_list")
    return render(
        request,
        "portal/form.html",
        {
            "title": "Edit faculty",
            "description": "Update faculty details, teaching assignments or password.",
            "form": form,
            "submit_label": "Save faculty",
            "cancel_url": reverse("faculty_list"),
            "faculty_form": True,
        },
    )


@login_required
@require_POST
def faculty_delete(request: HttpRequest, faculty_id: int) -> HttpResponse:
    _require_admin(request.user)
    faculty = get_object_or_404(
        User,
        pk=faculty_id,
        role=User.Role.FACULTY,
    )
    faculty_name = faculty.get_full_name() or faculty.username
    faculty.delete()
    messages.success(
        request,
        f"Faculty account for {faculty_name} was deleted.",
    )
    return redirect("faculty_list")


@login_required
def faculty_dashboard(request: HttpRequest) -> HttpResponse:
    if request.user.is_coaching_admin:
        return redirect("admin_dashboard")
    students = _students_for(request.user)
    assignments = _assignments_for(request.user)
    assessment_query = Assessment.objects.filter(
        offering__faculty_assignments__in=assignments
    )
    attendance_query = Attendance.objects.filter(
        offering__faculty_assignments__in=assignments
    )
    payments = FeePayment.objects.filter(student__in=students)
    context = {
        "student_count": students.filter(is_active=True).count(),
        "assignment_count": assignments.count(),
        "assessment_count": assessment_query.count(),
        "attendance_count": attendance_query.count(),
        "fees_total": payments.aggregate(total=Sum("amount"))["total"] or Decimal("0"),
        "recent_students": students.order_by("-enrolled_on", "full_name")[:5],
        "recent_payments": payments.select_related("student")[:5],
        "assigned_groups": assignments,
    }
    return render(request, "portal/faculty_dashboard.html", context)


@login_required
def admin_reports(request: HttpRequest) -> HttpResponse:
    _require_admin(request.user)
    student_counts = {
        item["class_group_id"]: item["count"]
        for item in Student.objects.filter(is_active=True)
        .values("class_group_id")
        .annotate(count=Count("id"))
    }
    attendance_counts = {
        item["offering__class_group_id"]: item["count"]
        for item in Attendance.objects.values("offering__class_group_id").annotate(
            count=Count("id")
        )
    }
    mark_counts = {
        item["assessment__offering__class_group_id"]: item["count"]
        for item in Mark.objects.values(
            "assessment__offering__class_group_id"
        ).annotate(count=Count("id"))
    }
    payment_totals = {
        item["student__class_group_id"]: item["total"] or Decimal("0")
        for item in FeePayment.objects.values("student__class_group_id").annotate(
            total=Sum("amount")
        )
    }
    rows = [
        {
            "values": [
                str(group),
                student_counts.get(group.pk, 0),
                group.subject_offerings.count(),
                attendance_counts.get(group.pk, 0),
                mark_counts.get(group.pk, 0),
                f"₹{payment_totals.get(group.pk, Decimal('0')):,.2f}",
            ]
        }
        for group in ClassGroup.objects.select_related("academic_year")
    ]
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Institute reports",
            "description": "Academic activity and fee collection by class group.",
            "columns": [
                "Academic group",
                "Active students",
                "Subject offerings",
                "Attendance records",
                "Marks entered",
                "Fees collected",
            ],
            "rows": rows,
            "show_create": False,
        },
    )


@login_required
def student_list(request: HttpRequest) -> HttpResponse:
    students = _students_for(request.user).prefetch_related(
        "subject_enrollments__offering__subject",
        "subject_enrollments__offering__faculty_assignments",
        "phone_numbers",
    )
    query = request.GET.get("q", "").strip()
    if query:
        search_filter = Q(full_name__icontains=query) | Q(roll_number__icontains=query)
        if request.user.is_coaching_admin:
            search_filter |= Q(phone__icontains=query) | Q(
                phone_numbers__number__icontains=query
            )
        students = students.filter(search_filter).distinct()
    rows = []
    for student in students:
        subjects = ", ".join(
            enrollment.offering.subject.name
            for enrollment in student.subject_enrollments.all()
            if request.user.is_coaching_admin
            or enrollment.offering.faculty_assignments.filter(
                faculty_id=request.user.id
            ).exists()
        )
        values = [
            student.full_name,
            student.roll_number,
            str(student.class_group),
            subjects or "—",
            "Active" if student.is_active else "Inactive",
        ]
        phones = ", ".join(
            phone.number for phone in student.phone_numbers.all()
        ) or student.phone or "—"
        values.extend([phones, student.address or "—"])
        row = {"values": values}
        if request.user.is_coaching_admin:
            row["edit_url"] = reverse("student_edit", args=[student.pk])
            row["delete_label"] = (
                "Archive student"
                if student.fee_payments.exists()
                or student.invoices.exists()
                or student.fee_adjustments.exists()
                else "Delete student"
            )
            row["delete_url"] = reverse("student_delete", args=[student.pk])
        else:
            row["edit_url"] = reverse("student_edit", args=[student.pk])
        rows.append(row)
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Students",
            "description": "All central student records and subject enrolments."
            if request.user.is_coaching_admin
            else "Read-only roster: only students enrolled in your assigned subjects are shown.",
            "columns": [
                "Student",
                "Roll no.",
                "Class",
                "Subject enrolments",
                "Status",
            ]
            + ["Mobile numbers", "Address"],
            "rows": rows,
            "create_url": reverse("student_create")
            if request.user.is_coaching_admin
            else "",
            "create_label": "student",
            "show_create": request.user.is_coaching_admin,
            "search": query,
        },
    )


@login_required
def student_create(request: HttpRequest) -> HttpResponse:
    _require_admin(request.user)
    if request.method == "POST":
        form = StudentForm(request.POST, user=request.user)
        if form.is_valid():
            student = form.save()
            form.save_enrollments(request.user)
            form.save_mobile_numbers()
            messages.success(request, f"{student.full_name} was added.")
            return redirect("student_list")
    else:
        form = StudentForm(user=request.user)
    return render(
        request,
        "portal/form.html",
        {
            "title": "Add student",
            "description": "Add a student profile and select the subjects they attend.",
            "form": form,
            "submit_label": "Add student",
            "cancel_url": reverse("student_list"),
            "student_form": True,
        },
    )


@login_required
@require_GET
def student_subject_options(request: HttpRequest) -> JsonResponse:
    _require_admin(request.user)
    class_group_id = request.GET.get("class_group")
    offerings = SubjectOffering.objects.none()
    if class_group_id:
        try:
            class_group_id = int(class_group_id)
        except ValueError:
            return JsonResponse(
                {"error": "Select a valid class group."},
                status=400,
            )
        offerings = SubjectOffering.objects.filter(
            class_group_id=class_group_id
        ).select_related("subject").order_by("subject__name")
    return JsonResponse(
        {
            "subjects": [
                {"id": offering.pk, "name": offering.subject.name}
                for offering in offerings
            ]
        }
    )


@login_required
def student_edit(request: HttpRequest, student_id: int) -> HttpResponse:
    students = _students_for(request.user)
    if not request.user.is_coaching_admin:
        students = students.filter(is_active=True)
    student = get_object_or_404(students, pk=student_id)
    if request.method == "POST":
        form = StudentForm(request.POST, instance=student, user=request.user)
        if form.is_valid():
            form.save()
            form.save_enrollments(request.user)
            form.save_mobile_numbers()
            messages.success(request, f"{student.full_name}'s details were updated.")
            return redirect("student_list")
    else:
        form = StudentForm(instance=student, user=request.user)
    return render(
        request,
        "portal/form.html",
        {
            "title": "Edit student",
            "description": "Update this student's profile and subject enrolments.",
            "form": form,
            "submit_label": "Save changes",
            "cancel_url": reverse("student_list"),
            "student_form": True,
            "faculty_student_edit": not request.user.is_coaching_admin,
        },
    )


@login_required
@require_POST
def student_delete(request: HttpRequest, student_id: int) -> HttpResponse:
    _require_admin(request.user)
    student = get_object_or_404(Student, pk=student_id)
    if (
        student.fee_payments.exists()
        or student.invoices.exists()
        or student.fee_adjustments.exists()
    ):
        student.is_active = False
        student.save(update_fields=["is_active"])
        messages.success(
            request,
            "This student has financial records, so the record was set inactive to preserve its history.",
        )
    else:
        student.delete()
        messages.success(request, "Student record deleted.")
    return redirect("student_list")


@login_required
def assessment_list(request: HttpRequest) -> HttpResponse:
    assessments = Assessment.objects.filter(
        offering__faculty_assignments__in=_assignments_for(request.user)
    ).select_related("offering__class_group", "offering__subject")
    rows = [
        {
            "values": [
                item.title,
                item.offering.subject.name,
                str(item.offering.class_group),
                item.held_on.strftime("%d %b %Y"),
                f"{item.max_marks:g}",
            ]
        }
        for item in assessments
    ]
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Assessments",
            "description": "Create tests and track each student's marks.",
            "columns": ["Assessment", "Subject", "Class", "Date", "Out of"],
            "rows": rows,
            "create_url": reverse("assessment_create"),
            "create_label": "assessment",
        },
    )


@login_required
def assessment_create(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = AssessmentForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Assessment created.")
            return redirect("assessment_list")
    else:
        form = AssessmentForm(user=request.user)
    return render(
        request,
        "portal/form.html",
        {
            "title": "Create assessment",
            "description": "Choose one of your subject groups and set the maximum score.",
            "form": form,
            "submit_label": "Create assessment",
            "cancel_url": reverse("assessment_list"),
        },
    )


@login_required
def mark_list(request: HttpRequest) -> HttpResponse:
    marks = Mark.objects.filter(
        assessment__offering__faculty_assignments__in=_assignments_for(request.user)
    ).select_related(
        "assessment__offering__subject",
        "assessment__offering__class_group",
        "student",
    )
    rows = [
        {
            "values": [
                mark.student.full_name,
                mark.assessment.title,
                mark.assessment.offering.subject.name,
                str(mark.assessment.offering.class_group),
                f"{mark.score:g} / {mark.assessment.max_marks:g}",
            ],
            "edit_url": reverse("mark_edit", args=[mark.pk]),
        }
        for mark in marks
    ]
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Marks",
            "description": "View and record student scores for your subject groups.",
            "columns": ["Student", "Assessment", "Subject", "Class", "Score"],
            "rows": rows,
            "create_url": reverse("mark_create"),
            "create_label": "mark",
        },
    )


@login_required
def mark_create(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = MarkForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Mark saved.")
            return redirect("mark_list")
    else:
        form = MarkForm(user=request.user)
    return render(
        request,
        "portal/form.html",
        {
            "title": "Add or update mark",
            "description": "Select an assessment and student to record a score; edit saved scores from the marks list.",
            "form": form,
            "submit_label": "Save mark",
            "cancel_url": reverse("mark_list"),
        },
    )


@login_required
def mark_edit(request: HttpRequest, mark_id: int) -> HttpResponse:
    mark = get_object_or_404(
        Mark.objects.filter(
            assessment__offering__faculty_assignments__in=_assignments_for(request.user)
        ),
        pk=mark_id,
    )
    if request.method == "POST":
        form = MarkForm(request.POST, instance=mark, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Mark updated.")
            return redirect("mark_list")
    else:
        form = MarkForm(instance=mark, user=request.user)
    return render(
        request,
        "portal/form.html",
        {
            "title": "Update mark",
            "description": "Correct the score for this student and assessment.",
            "form": form,
            "submit_label": "Update mark",
            "cancel_url": reverse("mark_list"),
        },
    )


@login_required
def attendance_list(request: HttpRequest) -> HttpResponse:
    records = Attendance.objects.filter(
        offering__faculty_assignments__in=_assignments_for(request.user)
    ).select_related("offering__subject", "offering__class_group", "student")
    rows = [
        {
            "values": [
                record.date.strftime("%d %b %Y"),
                record.student.full_name,
                record.offering.subject.name,
                str(record.offering.class_group),
                record.get_status_display(),
            ]
        }
        for record in records
    ]
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Attendance",
            "description": "Record attendance for students in your assigned subjects.",
            "columns": ["Date", "Student", "Subject", "Class", "Status"],
            "rows": rows,
            "create_url": reverse("attendance_create"),
            "create_label": "attendance record",
        },
    )


@login_required
def attendance_create(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    if request.method == "POST":
        form_data = request.POST
    elif request.GET.get("offering"):
        form_data = request.GET.copy()
        form_data.setdefault("date", today.isoformat())
    else:
        form_data = None
    form = DailyAttendanceForm(form_data, user=request.user)
    form_valid = form.is_bound and form.is_valid()
    offering = form.cleaned_data.get("offering") if form_valid else None
    students = []
    locked = False
    saved_statuses = {}
    recorded_student_ids = set()
    enrolled_ids = set()
    if offering:
        students = list(Student.objects.filter(
            is_active=True,
            subject_enrollments__offering=offering,
        ).order_by("roll_number", "full_name"))
        enrolled_ids = {student.pk for student in students}
        saved_statuses = dict(
            Attendance.objects.filter(
                offering=offering,
                date=today,
                student_id__in=enrolled_ids,
            ).values_list("student_id", "status")
        )
        recorded_student_ids = set(saved_statuses)
        locked = bool(enrolled_ids) and enrolled_ids.issubset(
            recorded_student_ids
        )
        for student in students:
            student.attendance_today_status = saved_statuses.get(student.pk)

    if request.method == "POST" and form_valid:
        if locked:
            messages.error(request, "Attendance for this subject has already been submitted today.")
        else:
            pending_ids = enrolled_ids - recorded_student_ids
            raw_present_ids = request.POST.getlist("present_student")
            try:
                present_ids = {int(student_id) for student_id in raw_present_ids}
            except ValueError:
                form.add_error(None, "The submitted student list is invalid.")
                present_ids = set()

            if not form.non_field_errors():
                if not present_ids.issubset(pending_ids):
                    form.add_error(
                        None,
                        "Attendance can only be submitted for unrecorded students enrolled in this subject.",
                    )
                elif not enrolled_ids:
                    form.add_error(None, "There are no active students enrolled in this subject.")
                else:
                    try:
                        with transaction.atomic():
                            current_records = set(
                                Attendance.objects.filter(
                                    offering=offering,
                                    date=today,
                                    student_id__in=enrolled_ids,
                                ).values_list("student_id", flat=True)
                            )
                            new_ids = enrolled_ids - current_records
                            if not new_ids:
                                raise IntegrityError("Attendance already submitted.")
                            Attendance.objects.bulk_create(
                                [
                                    Attendance(
                                        offering=offering,
                                        student_id=student_id,
                                        date=today,
                                        status=(
                                            Attendance.Status.PRESENT
                                            if student_id in present_ids
                                            else Attendance.Status.ABSENT
                                        ),
                                    )
                                    for student_id in new_ids
                                ]
                            )
                    except IntegrityError:
                        saved_ids = set(
                            Attendance.objects.filter(
                                offering=offering,
                                date=today,
                                student_id__in=enrolled_ids,
                            ).values_list("student_id", flat=True)
                        )
                        if not enrolled_ids.issubset(saved_ids):
                            raise
                        messages.error(
                            request,
                            "Attendance was already submitted for this subject today.",
                        )
                    else:
                        messages.success(request, "Today's attendance was submitted.")
                        return redirect(
                            f"{reverse('attendance_create')}?offering={offering.pk}&date={today.isoformat()}"
                        )

    return render(
        request,
        "portal/attendance_form.html",
        {
            "title": "Record attendance",
            "description": "Choose your subject, mark present students and submit today's attendance once.",
            "form": form,
            "offering": offering,
            "students": students,
            "attendance_locked": locked,
            "today": today,
            "cancel_url": reverse("attendance_list"),
        },
    )


@login_required
def fee_list(request: HttpRequest) -> HttpResponse:
    payments = FeePayment.objects.filter(
        student__in=_students_for(request.user)
    ).select_related("student", "recorded_by")
    rows = [
        {
            "values": [
                payment.receipt_number,
                payment.academic_year.name,
                payment.student.full_name,
                payment.paid_on.strftime("%d %b %Y"),
                f"₹{payment.amount:,.2f}",
                payment.get_method_display(),
                payment.recorded_by.get_full_name()
                if payment.recorded_by
                else "—",
            ]
        }
        for payment in payments
    ]
    total = payments.aggregate(total=Sum("amount"))["total"] or Decimal("0")
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Fee receipts",
            "description": f"Payments recorded for your visible students · Total ₹{total:,.2f}",
            "columns": [
                "Receipt no.",
                "Academic year",
                "Student",
                "Paid on",
                "Amount",
                "Method",
                "Recorded by",
            ],
            "rows": rows,
            "create_url": reverse("fee_create"),
            "create_label": "fee receipt",
        },
    )


@login_required
def fee_create(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = FeePaymentForm(request.POST, user=request.user)
        if form.is_valid():
            try:
                payment = record_fee_payment(
                    user=request.user,
                    student=form.cleaned_data["student"],
                    invoice=form.cleaned_data["invoice"],
                    receipt_number=form.cleaned_data["receipt_number"],
                    amount=form.cleaned_data["amount"],
                    paid_on=form.cleaned_data["paid_on"],
                    method=form.cleaned_data["method"],
                    note=form.cleaned_data["note"],
                )
            except ValidationError as error:
                for message in error.messages:
                    form.add_error(None, message)
            else:
                messages.success(
                    request, f"Receipt {payment.receipt_number} was recorded."
                )
                return redirect("fee_list")
    else:
        form = FeePaymentForm(user=request.user)
    return render(
        request,
        "portal/form.html",
        {
            "title": "Record fee payment",
            "description": (
                "Enter a receipt number for a student visible to your account. "
                "Receipt numbers must be unique within the academic year."
            ),
            "form": form,
            "submit_label": "Record payment",
            "cancel_url": reverse("fee_list"),
        },
    )


@login_required
def invoice_list(request: HttpRequest) -> HttpResponse:
    if not request.user.is_coaching_admin:
        raise PermissionDenied
    invoices = Invoice.objects.select_related("student", "period")
    rows = [
        {
            "values": [
                invoice.number,
                invoice.student.full_name,
                str(invoice.period),
                f"₹{invoice.total_due:,.2f}",
                f"₹{invoice.amount_paid:,.2f}",
                f"₹{invoice.balance:,.2f}",
                Invoice.Status(invoice.current_status).label,
            ]
        }
        for invoice in invoices
    ]
    return render(
        request,
        "portal/record_list.html",
        {
            "title": "Invoices",
            "description": "Combined subject fees and outstanding balances.",
            "columns": [
                "Invoice",
                "Student",
                "Billing period",
                "Total due",
                "Paid",
                "Balance",
                "Status",
            ],
            "rows": rows,
            "create_url": reverse("invoice_generate"),
            "create_label": "invoice",
        },
    )


@login_required
def invoice_generate(request: HttpRequest) -> HttpResponse:
    if not request.user.is_coaching_admin:
        raise PermissionDenied
    if request.method == "POST":
        form = InvoiceGenerationForm(request.POST)
        if form.is_valid():
            try:
                invoice = create_invoice(
                    form.cleaned_data["student"], form.cleaned_data["period"]
                )
            except ValidationError as error:
                for message in error.messages:
                    form.add_error(None, message)
            else:
                messages.success(request, f"Invoice {invoice.number} was generated.")
                return redirect("invoice_list")
    else:
        form = InvoiceGenerationForm()
    return render(
        request,
        "portal/form.html",
        {
            "title": "Generate combined invoice",
            "description": "Create one invoice for all of a student's enrolled subjects in a billing period.",
            "form": form,
            "submit_label": "Generate invoice",
            "cancel_url": reverse("invoice_list"),
        },
    )
