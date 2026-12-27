from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    AcademicYear,
    Assessment,
    Attendance,
    BillingPeriod,
    ClassGroup,
    DiscountPolicy,
    FacultyAssignment,
    FeeStructure,
    FeePayment,
    Invoice,
    Mark,
    PaymentAllocation,
    Student,
    StudentPhone,
    StudentFeeAdjustment,
    StudentEnrollment,
    Subject,
    SubjectOffering,
)
from .academic_setup import create_default_academic_groups
from .services import create_invoice, record_fee_payment

User = get_user_model()


class CoachingPortalTests(TestCase):
    def setUp(self):
        self.year = AcademicYear.objects.create(name="2026-27", is_current=True)
        self.period = BillingPeriod.objects.create(
            academic_year=self.year,
            name="Term 1",
            starts_on=date(2026, 6, 1),
            ends_on=date(2026, 10, 31),
            due_on=date(2026, 7, 31),
        )
        self.group = ClassGroup.objects.create(
            academic_year=self.year,
            grade=9,
            medium=ClassGroup.Medium.GUJARATI,
        )
        self.math = Subject.objects.create(name="Mathematics")
        self.science = Subject.objects.create(name="Science")
        self.faculty = User.objects.create_user(
            username="maths", password="StrongPass123", is_active=True
        )
        self.other_faculty = User.objects.create_user(
            username="science", password="StrongPass123", is_active=True
        )
        self.math_offering = SubjectOffering.objects.create(
            class_group=self.group, subject=self.math
        )
        self.science_offering = SubjectOffering.objects.create(
            class_group=self.group, subject=self.science
        )
        self.math_assignment = FacultyAssignment.objects.create(
            faculty=self.faculty, offering=self.math_offering
        )
        self.science_assignment = FacultyAssignment.objects.create(
            faculty=self.other_faculty, offering=self.science_offering
        )
        self.math_student = Student.objects.create(
            full_name="Asha Patel",
            class_group=self.group,
            roll_number="09",
            enrolled_on=date(2026, 6, 1),
        )
        self.science_student = Student.objects.create(
            full_name="Ravi Shah",
            class_group=self.group,
            roll_number="10",
            enrolled_on=date(2026, 6, 1),
        )
        StudentEnrollment.objects.create(
            student=self.math_student, offering=self.math_offering
        )
        StudentEnrollment.objects.create(
            student=self.math_student, offering=self.science_offering
        )
        StudentEnrollment.objects.create(
            student=self.science_student, offering=self.science_offering
        )
        self.assessment = Assessment.objects.create(
            offering=self.math_offering,
            title="Unit test",
            held_on=date(2026, 7, 1),
            max_marks=Decimal("50"),
        )
        self.other_assessment = Assessment.objects.create(
            offering=self.science_offering,
            title="Science quiz",
            held_on=date(2026, 7, 1),
            max_marks=Decimal("20"),
        )

    def test_faculty_sees_only_students_in_assigned_subjects(self):
        self.client.login(username="maths", password="StrongPass123")

        response = self.client.get(reverse("student_list"))
        self.assertContains(response, "Asha Patel")
        self.assertNotContains(response, "Ravi Shah")
        self.assertEqual(
            self.client.get(reverse("student_edit", args=[self.science_student.pk])).status_code,
            404,
        )
        self.assertTrue(
            StudentEnrollment.objects.filter(
                student=self.math_student, offering=self.science_offering
            ).exists()
        )

    def test_faculty_can_update_shared_profile_for_an_enrolled_student(self):
        self.client.force_login(self.faculty)
        StudentPhone.objects.create(
            student=self.math_student,
            number="9000000000",
            label=StudentPhone.Label.STUDENT,
            is_primary=True,
        )
        self.assertContains(
            self.client.get(reverse("student_edit", args=[self.math_student.pk])),
            "9000000000",
        )
        response = self.client.post(
            reverse("student_edit", args=[self.math_student.pk]),
            {
                "full_name": "Asha Updated",
                "roll_number": "09",
                "guardian_name": "Updated Guardian",
                "address": "Updated address",
                "mobile_numbers": "9876543210\n9876543211",
                "enrolled_on": "2026-06-01",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("student_list"))
        self.math_student.refresh_from_db()
        self.assertEqual(self.math_student.full_name, "Asha Updated")
        self.assertEqual(self.math_student.class_group, self.group)
        self.assertEqual(self.math_student.subject_enrollments.count(), 2)
        self.assertEqual(self.math_student.address, "Updated address")
        self.client.force_login(self.other_faculty)
        shared_roster = self.client.get(reverse("student_list"))
        self.assertContains(shared_roster, "Asha Updated")
        self.assertContains(shared_roster, "Updated address")
        self.assertContains(shared_roster, "9876543210")

    def test_faculty_cannot_edit_students_outside_their_assigned_subjects(self):
        self.client.force_login(self.faculty)

        response = self.client.get(
            reverse("student_edit", args=[self.science_student.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_admin_can_create_faculty_and_assign_subjects_by_standard(self):
        english_group = ClassGroup.objects.create(
            academic_year=self.year,
            grade=9,
            medium=ClassGroup.Medium.ENGLISH,
        )
        english_math = SubjectOffering.objects.create(
            class_group=english_group,
            subject=self.math,
        )
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("faculty_create"),
            {
                "full_name": "Nina Sharma",
                "username": "nina",
                "mobile_number": "9876543210",
                "standards": ["9"],
                "subjects": ["Mathematics"],
                "password1": "Faculty-Login-2026!",
                "password2": "Faculty-Login-2026!",
            },
        )

        self.assertRedirects(response, reverse("faculty_list"))
        faculty = User.objects.get(username="nina")
        self.assertEqual(faculty.get_full_name(), "Nina Sharma")
        self.assertEqual(faculty.mobile_number, "9876543210")
        self.assertTrue(faculty.must_change_password)
        self.assertNotEqual(faculty.password, "Faculty-Login-2026!")
        self.assertTrue(faculty.check_password("Faculty-Login-2026!"))
        self.assertEqual(
            set(faculty.teaching_assignments.values_list("offering_id", flat=True)),
            {self.math_offering.pk, english_math.pk},
        )

        faculty.must_change_password = False
        faculty.save(update_fields=["must_change_password"])
        self.client.force_login(faculty)
        roster = self.client.get(reverse("student_list"))
        self.assertContains(roster, "Asha Patel")
        self.assertNotContains(roster, "Ravi Shah")

    def test_admin_can_update_faculty_details_and_teaching_assignments(self):
        faculty = User.objects.create_user(
            username="teacher",
            password="Faculty-Login-2026!",
            first_name="Old",
            mobile_number="9000000000",
        )
        FacultyAssignment.objects.create(
            faculty=faculty,
            offering=self.math_offering,
        )
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("faculty_edit", args=[faculty.pk]),
            {
                "full_name": "Updated Teacher",
                "username": "teacher",
                "mobile_number": "9111111111",
                "standards": ["9"],
                "subjects": ["Science"],
                "password1": "",
                "password2": "",
            },
        )

        self.assertRedirects(response, reverse("faculty_list"))
        faculty.refresh_from_db()
        self.assertEqual(faculty.get_full_name(), "Updated Teacher")
        self.assertEqual(faculty.mobile_number, "9111111111")
        self.assertTrue(faculty.check_password("Faculty-Login-2026!"))
        self.assertEqual(
            set(faculty.teaching_assignments.values_list("offering_id", flat=True)),
            {self.science_offering.pk},
        )

    def test_admin_can_delete_faculty_and_their_assignments(self):
        faculty = User.objects.create_user(
            username="teacher",
            password="Faculty-Login-2026!",
        )
        FacultyAssignment.objects.create(
            faculty=faculty,
            offering=self.math_offering,
        )
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.post(reverse("faculty_delete", args=[faculty.pk]))

        self.assertRedirects(response, reverse("faculty_list"))
        self.assertFalse(User.objects.filter(pk=faculty.pk).exists())
        self.assertFalse(
            FacultyAssignment.objects.filter(faculty_id=faculty.pk).exists()
        )

    def test_faculty_cannot_manage_other_faculty_accounts(self):
        self.client.force_login(self.faculty)

        self.assertEqual(self.client.get(reverse("faculty_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("faculty_create")).status_code, 403)

    def test_faculty_subject_choices_follow_selected_standards(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.get(
            reverse("faculty_subject_options"),
            {"standards": ["9"]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.json()["subjects"]),
            {"Mathematics", "Science"},
        )
        self.assertEqual(
            self.client.get(
                reverse("faculty_subject_options"),
                {"standards": ["8"]},
            ).status_code,
            400,
        )

    def test_faculty_cannot_remove_a_student_from_the_central_roster(self):
        self.client.login(username="maths", password="StrongPass123")

        response = self.client.post(
            reverse("student_delete", args=[self.math_student.pk])
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Student.objects.filter(pk=self.math_student.pk).exists())
        self.assertTrue(
            StudentEnrollment.objects.filter(
                student=self.math_student, offering=self.math_offering
            ).exists()
        )
        self.assertTrue(
            StudentEnrollment.objects.filter(
                student=self.math_student, offering=self.science_offering
            ).exists()
        )

    def test_faculty_cannot_record_marks_for_another_facultys_assessment(self):
        self.client.login(username="maths", password="StrongPass123")
        response = self.client.post(
            reverse("mark_create"),
            {
                "assessment": self.other_assessment.pk,
                "student": self.math_student.pk,
                "score": "10",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.other_assessment.marks.filter(student=self.math_student).exists()
        )
        self.assertContains(response, "Select a valid choice")

    def test_faculty_cannot_create_fee_receipt_for_student_outside_their_roster(self):
        self.client.login(username="maths", password="StrongPass123")
        response = self.client.post(
            reverse("fee_create"),
            {
                "student": self.science_student.pk,
                "receipt_number": "FAC-001",
                "amount": "500",
                "paid_on": "2026-07-02",
                "method": "cash",
                "note": "",
                "invoice": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(FeePayment.objects.count(), 0)

    def test_faculty_can_enter_receipt_number_and_form_rejects_duplicates(self):
        self.client.force_login(self.faculty)
        first_response = self.client.post(
            reverse("fee_create"),
            {
                "student": self.math_student.pk,
                "receipt_number": "CASH-2026-01",
                "amount": "500",
                "paid_on": "2026-07-02",
                "method": "cash",
                "note": "",
                "invoice": "",
            },
        )

        self.assertRedirects(first_response, reverse("fee_list"))
        self.assertTrue(
            FeePayment.objects.filter(receipt_number="CASH-2026-01").exists()
        )

        self.client.force_login(self.other_faculty)
        duplicate_response = self.client.post(
            reverse("fee_create"),
            {
                "student": self.science_student.pk,
                "receipt_number": "CASH-2026-01",
                "amount": "500",
                "paid_on": "2026-07-02",
                "method": "cash",
                "note": "",
                "invoice": "",
            },
        )

        self.assertEqual(duplicate_response.status_code, 200)
        self.assertContains(
            duplicate_response,
            "This receipt number is already used in this academic year.",
        )
        self.assertEqual(FeePayment.objects.count(), 1)

    def test_authenticated_pages_render_for_faculty(self):
        self.client.login(username="maths", password="StrongPass123")
        for route_name in (
            "dashboard",
            "student_list",
            "assessment_list",
            "mark_list",
            "attendance_list",
            "fee_list",
            "student_create",
            "assessment_create",
            "mark_create",
            "attendance_create",
            "fee_create",
            "invoice_list",
            "faculty_dashboard",
            "admin_dashboard",
            "admin_reports",
        ):
            with self.subTest(route=route_name):
                expected = (
                    403
                    if route_name
                    in ("invoice_list", "admin_reports", "student_create")
                    else 302
                    if route_name in ("dashboard", "admin_dashboard")
                    else 200
                )
                self.assertEqual(self.client.get(reverse(route_name)).status_code, expected)

    def test_attendance_roster_is_subject_specific_and_locks_after_one_submission(self):
        second_math_student = Student.objects.create(
            full_name="Meera Patel",
            class_group=self.group,
            roll_number="11",
            enrolled_on=date(2026, 6, 1),
        )
        StudentEnrollment.objects.create(
            student=second_math_student, offering=self.math_offering
        )
        self.client.force_login(self.faculty)
        today = timezone.localdate()
        url = reverse("attendance_create")

        response = self.client.get(
            url,
            {"offering": self.math_offering.pk, "date": today.isoformat()},
        )
        self.assertContains(response, "Asha Patel")
        self.assertContains(response, "Meera Patel")
        self.assertNotContains(response, "Ravi Shah")

        response = self.client.post(
            url,
            {
                "offering": self.math_offering.pk,
                "date": today.isoformat(),
                "present_student": [self.math_student.pk],
            },
        )
        self.assertRedirects(
            response,
            f"{url}?offering={self.math_offering.pk}&date={today.isoformat()}",
        )
        self.assertEqual(
            set(
                Attendance.objects.filter(
                    offering=self.math_offering, date=today
                ).values_list("student_id", "status")
            ),
            {
                (self.math_student.pk, Attendance.Status.PRESENT),
                (second_math_student.pk, Attendance.Status.ABSENT),
            },
        )

        response = self.client.get(
            url,
            {"offering": self.math_offering.pk, "date": today.isoformat()},
        )
        self.assertContains(response, "Submitted today")
        self.assertContains(response, "disabled")

        self.client.post(
            url,
            {
                "offering": self.math_offering.pk,
                "date": today.isoformat(),
                "present_student": [second_math_student.pk],
            },
        )
        self.assertEqual(
            Attendance.objects.filter(
                offering=self.math_offering, date=today
            ).count(),
            2,
        )

    def test_attendance_rejects_past_dates_and_unassigned_subjects(self):
        self.client.force_login(self.faculty)
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        url = reverse("attendance_create")

        response = self.client.post(
            url,
            {
                "offering": self.math_offering.pk,
                "date": yesterday.isoformat(),
                "present_student": [self.math_student.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Attendance.objects.exists())

        response = self.client.post(
            url,
            {
                "offering": self.science_offering.pk,
                "date": today.isoformat(),
                "present_student": [self.math_student.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Attendance.objects.exists())

    def test_partial_existing_attendance_can_be_completed_without_overwriting_saved_rows(self):
        second_math_student = Student.objects.create(
            full_name="Meera Patel",
            class_group=self.group,
            roll_number="11",
            enrolled_on=date(2026, 6, 1),
        )
        StudentEnrollment.objects.create(
            student=second_math_student, offering=self.math_offering
        )
        today = timezone.localdate()
        Attendance.objects.create(
            offering=self.math_offering,
            student=self.math_student,
            date=today,
            status=Attendance.Status.ABSENT,
        )
        self.client.force_login(self.faculty)
        url = reverse("attendance_create")

        response = self.client.get(
            url,
            {"offering": self.math_offering.pk, "date": today.isoformat()},
        )

        self.assertContains(response, "Already absent")
        self.assertNotContains(response, "Submitted today")
        self.client.post(
            url,
            {
                "offering": self.math_offering.pk,
                "date": today.isoformat(),
                "present_student": [second_math_student.pk],
            },
        )
        self.assertEqual(
            Attendance.objects.get(
                offering=self.math_offering,
                student=self.math_student,
                date=today,
            ).status,
            Attendance.Status.ABSENT,
        )
        self.assertEqual(
            Attendance.objects.get(
                offering=self.math_offering,
                student=second_math_student,
                date=today,
            ).status,
            Attendance.Status.PRESENT,
        )
        response = self.client.get(
            url,
            {"offering": self.math_offering.pk, "date": today.isoformat()},
        )
        self.assertContains(response, "Submitted today")

    def test_attendance_rejects_posted_students_outside_selected_subject(self):
        self.client.force_login(self.faculty)

        response = self.client.post(
            reverse("attendance_create"),
            {
                "offering": self.math_offering.pk,
                "date": timezone.localdate().isoformat(),
                "present_student": [self.science_student.pk],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "students enrolled in this subject")
        self.assertFalse(Attendance.objects.exists())

    def test_attendance_page_starts_with_today_without_premature_validation_errors(self):
        self.client.force_login(self.faculty)

        response = self.client.get(reverse("attendance_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="%s"' % timezone.localdate().isoformat())
        self.assertNotContains(response, "This field is required")

    def test_admin_student_edit_can_change_group_and_subjects_together(self):
        target_group = ClassGroup.objects.create(
            academic_year=self.year,
            grade=10,
            medium=ClassGroup.Medium.GUJARATI,
        )
        target_offering = SubjectOffering.objects.create(
            class_group=target_group,
            subject=self.math,
        )
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("student_edit", args=[self.math_student.pk]),
            {
                "full_name": self.math_student.full_name,
                "class_group": target_group.pk,
                "roll_number": "10-A",
                "guardian_name": self.math_student.guardian_name,
                "address": self.math_student.address,
                "mobile_numbers": "9876543210",
                "enrolled_on": "2026-06-01",
                "is_active": "on",
                "offerings": [target_offering.pk],
            },
        )

        self.assertRedirects(response, reverse("student_list"))
        self.math_student.refresh_from_db()
        self.assertEqual(self.math_student.class_group, target_group)
        self.assertEqual(
            list(
                self.math_student.subject_enrollments.values_list(
                    "offering_id", flat=True
                )
            ),
            [target_offering.pk],
        )

    def test_public_home_welcomes_visitors_and_provides_sign_in(self):
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "WELCOME TO STC COACHING CLASSES")
        self.assertContains(response, "Gujarati &amp; English medium")
        self.assertContains(response, reverse("login"))

    def test_academic_year_setup_creates_requested_default_groups_and_subjects(self):
        academic_year = AcademicYear.objects.create(name="2027-28")
        create_default_academic_groups(academic_year)

        self.assertEqual(
            ClassGroup.objects.filter(academic_year=academic_year).count(), 12
        )
        science_group = ClassGroup.objects.get(
            academic_year=academic_year,
            grade=11,
            medium=ClassGroup.Medium.ENGLISH,
            stream=ClassGroup.Stream.SCIENCE,
        )
        commerce_group = ClassGroup.objects.get(
            academic_year=academic_year,
            grade=12,
            medium=ClassGroup.Medium.GUJARATI,
            stream=ClassGroup.Stream.COMMERCE,
        )
        self.assertEqual(
            set(
                science_group.subject_offerings.values_list(
                    "subject__name", flat=True
                )
            ),
            {"Physics", "Chemistry", "Maths", "Biology"},
        )
        self.assertEqual(
            set(
                commerce_group.subject_offerings.values_list(
                    "subject__name", flat=True
                )
            ),
            {"Acc", "Stat", "Eco", "BA"},
        )
        create_default_academic_groups(academic_year)
        self.assertEqual(
            ClassGroup.objects.filter(academic_year=academic_year).count(), 12
        )

    def test_admin_creating_academic_year_provisions_default_class_groups(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:portal_academicyear_add"),
            {
                "name": "2027-28",
                "starts_on": "",
                "ends_on": "",
                "is_current": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        academic_year = AcademicYear.objects.get(name="2027-28")
        self.assertEqual(academic_year.class_groups.count(), 12)
        ninth_gujarati = academic_year.class_groups.get(
            grade=9, medium=ClassGroup.Medium.GUJARATI
        )
        self.assertEqual(ninth_gujarati.subject_offerings.count(), 4)

    def test_student_subject_options_follow_selected_class_group(self):
        academic_year = AcademicYear.objects.create(name="2027-28")
        create_default_academic_groups(academic_year)
        group = ClassGroup.objects.get(
            academic_year=academic_year,
            grade=9,
            medium=ClassGroup.Medium.GUJARATI,
        )
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.get(
            reverse("student_subject_options"),
            {"class_group": group.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["name"] for item in response.json()["subjects"]},
            {"Maths", "Science", "Social Science", "English"},
        )
        self.assertEqual(
            self.client.get(
                reverse("student_subject_options"),
                {"class_group": "invalid"},
            ).status_code,
            400,
        )

    def test_student_creation_shows_setup_link_when_no_class_groups_exist(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)
        Student.objects.all().delete()
        Assessment.objects.all().delete()
        SubjectOffering.objects.all().delete()
        ClassGroup.objects.all().delete()

        response = self.client.get(reverse("student_create"))

        self.assertContains(response, "No class groups are set up yet")
        self.assertContains(response, reverse("admin:portal_academicyear_changelist"))

    def test_django_admin_student_entry_uses_dynamic_subject_form(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("admin:portal_student_add"))

        self.assertRedirects(response, reverse("student_create"))

    def test_home_routes_authenticated_users_to_their_role_dashboard(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)
        self.assertRedirects(
            self.client.get(reverse("dashboard")), reverse("admin_dashboard")
        )

        self.client.force_login(self.faculty)
        self.assertRedirects(
            self.client.get(reverse("dashboard")), reverse("faculty_dashboard")
        )

    def test_authenticated_pages_show_working_logout_button(self):
        self.client.force_login(self.faculty)

        response = self.client.get(reverse("faculty_dashboard"))

        self.assertContains(response, "Log out")
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_faculty_can_update_existing_marks(self):
        mark = Mark.objects.create(
            assessment=self.assessment,
            student=self.math_student,
            score=Decimal("31"),
        )
        self.client.login(username="maths", password="StrongPass123")

        response = self.client.post(
            reverse("mark_edit", args=[mark.pk]),
            {
                "assessment": self.assessment.pk,
                "student": self.math_student.pk,
                "score": "42",
            },
        )

        self.assertRedirects(response, reverse("mark_list"))
        mark.refresh_from_db()
        self.assertEqual(mark.score, Decimal("42"))

    def test_fee_history_is_preserved_when_admin_removes_student(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        FeePayment.objects.create(
            student=self.math_student,
            academic_year=self.year,
            receipt_number="RCPT-001",
            amount=Decimal("1200.00"),
            paid_on=date(2026, 7, 2),
            recorded_by=admin,
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("student_delete", args=[self.math_student.pk])
        )

        self.assertRedirects(response, reverse("student_list"))
        self.math_student.refresh_from_db()
        self.assertFalse(self.math_student.is_active)
        self.assertEqual(self.math_student.fee_payments.count(), 1)

    def test_public_faculty_registration_is_not_available(self):
        self.assertEqual(self.client.get("/register/").status_code, 404)

    def test_createsuperuser_sets_owner_admin_role_and_admin_login(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertTrue(admin.is_coaching_admin)
        self.assertTrue(self.client.login(username="owner", password="StrongPass123"))
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_admin_dashboard_and_reports_show_institute_wide_data(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)

        self.assertContains(self.client.get(reverse("admin_dashboard")), "Institute overview")
        self.assertContains(self.client.get(reverse("admin_reports")), str(self.group))
        self.assertRedirects(
            self.client.get(reverse("faculty_dashboard")),
            reverse("admin_dashboard"),
        )

    def test_sign_in_routes_each_role_to_their_own_dashboard(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        response = self.client.post(
            reverse("login"),
            {"username": admin.username, "password": "StrongPass123"},
            follow=True,
        )
        self.assertContains(response, "Institute overview")
        self.assertEqual(response.redirect_chain[-1][0], reverse("admin_dashboard"))

        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": self.faculty.username, "password": "StrongPass123"},
            follow=True,
        )
        self.assertContains(response, "FACULTY WORKSPACE")
        self.assertEqual(response.redirect_chain[-1][0], reverse("faculty_dashboard"))

    def test_admin_can_manage_student_details_and_multiple_phone_numbers(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(admin)
        response = self.client.post(
            reverse("student_create"),
            {
                "full_name": "Nisha Patel",
                "class_group": self.group.pk,
                "roll_number": "11",
                "guardian_name": "Parent Patel",
                "address": "Ahmedabad",
                "mobile_numbers": "9876543210\n9876543211\n9876543212",
                "enrolled_on": "2026-06-01",
                "is_active": "on",
                "offerings": [self.math_offering.pk, self.science_offering.pk],
            },
        )

        self.assertRedirects(response, reverse("student_list"))
        student = Student.objects.get(roll_number="11")
        self.assertEqual(student.address, "Ahmedabad")
        self.assertEqual(student.phone_numbers.count(), 3)
        self.assertEqual(
            list(student.phone_numbers.values_list("is_primary", flat=True)),
            [True, False, False],
        )
        self.assertEqual(student.subject_enrollments.count(), 2)

    def test_faculty_cannot_enter_django_admin_or_gain_staff_flag(self):
        self.faculty.is_staff = True
        self.faculty.save()
        self.faculty.refresh_from_db()
        self.assertFalse(self.faculty.is_staff)
        self.client.login(username="maths", password="StrongPass123")
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_owner_creates_faculty_with_hashed_one_time_password(self):
        owner = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(owner)

        response = self.client.post(
            reverse("admin:portal_user_add"),
            {
                "username": "newfaculty",
                "first_name": "New",
                "last_name": "Faculty",
                "email": "newfaculty@example.com",
                "password1": "Temporary-Faculty-2026!",
                "password2": "Temporary-Faculty-2026!",
            },
        )

        self.assertEqual(response.status_code, 302)
        faculty = User.objects.get(username="newfaculty")
        self.assertTrue(faculty.is_active)
        self.assertFalse(faculty.is_staff)
        self.assertFalse(faculty.is_superuser)
        self.assertEqual(faculty.role, User.Role.FACULTY)
        self.assertTrue(faculty.must_change_password)
        self.assertNotEqual(faculty.password, "Temporary-Faculty-2026!")
        self.assertTrue(faculty.check_password("Temporary-Faculty-2026!"))

    def test_owner_password_reset_forces_faculty_password_change(self):
        owner = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        self.client.force_login(owner)

        response = self.client.post(
            reverse("admin:auth_user_password_change", args=[self.faculty.pk]),
            {
                "password1": "Reset-Faculty-2026!",
                "password2": "Reset-Faculty-2026!",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.faculty.refresh_from_db()
        self.assertTrue(self.faculty.must_change_password)
        self.assertTrue(self.faculty.check_password("Reset-Faculty-2026!"))

    def test_temporary_password_requires_change_before_dashboard_access(self):
        faculty = User.objects.create_user(
            username="temporary",
            password="Temporary-Faculty-2026!",
            must_change_password=True,
        )
        self.assertTrue(self.client.login(username="temporary", password="Temporary-Faculty-2026!"))

        response = self.client.get(reverse("dashboard"))

        self.assertRedirects(response, reverse("password_change"))
        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "Temporary-Faculty-2026!",
                "new_password1": "Permanent-Faculty-2026!",
                "new_password2": "Permanent-Faculty-2026!",
            },
        )
        self.assertRedirects(response, reverse("password_change_done"))
        faculty.refresh_from_db()
        self.assertFalse(faculty.must_change_password)
        self.assertTrue(faculty.check_password("Permanent-Faculty-2026!"))
        self.assertRedirects(
            self.client.get(reverse("dashboard")), reverse("faculty_dashboard")
        )

    @override_settings(DEBUG=False)
    def test_custom_not_found_page_is_rendered(self):
        response = self.client.get("/does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "We could not find that page.", status_code=404)

    def test_class_group_rejects_science_or_commerce_for_standards_nine_and_ten(self):
        group = ClassGroup(
            academic_year=self.year,
            grade=9,
            medium=ClassGroup.Medium.ENGLISH,
            stream=ClassGroup.Stream.COMMERCE,
        )

        with self.assertRaises(ValidationError):
            group.full_clean()

    def test_invoice_combines_enrolled_subjects_discounts_and_adjustments(self):
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )
        FeeStructure.objects.create(
            offering=self.math_offering, period=self.period, amount=Decimal("1000")
        )
        FeeStructure.objects.create(
            offering=self.science_offering, period=self.period, amount=Decimal("800")
        )
        DiscountPolicy.objects.create(
            period=self.period,
            name="Sibling offer",
            kind=DiscountPolicy.Kind.PERCENT,
            value=Decimal("10"),
        )
        StudentFeeAdjustment.objects.create(
            student=self.math_student,
            period=self.period,
            amount=Decimal("-120"),
            reason="Approved concession",
            created_by=admin,
        )

        invoice = create_invoice(self.math_student, self.period)

        self.assertEqual(invoice.subtotal, Decimal("1800"))
        self.assertEqual(invoice.standard_discount, Decimal("180"))
        self.assertEqual(invoice.adjustment_total, Decimal("-120"))
        self.assertEqual(invoice.total_due, Decimal("1500"))
        self.assertEqual(invoice.lines.count(), 4)

    def test_faculty_entered_receipt_number_is_unique_across_faculty(self):
        first = record_fee_payment(
            user=self.faculty,
            student=self.math_student,
            receipt_number="STC-001",
            amount="100",
            paid_on=date(2026, 7, 2),
            method=FeePayment.Method.CASH,
        )
        with self.assertRaisesMessage(
            ValidationError, "already used in this academic year"
        ):
            record_fee_payment(
                user=self.other_faculty,
                student=self.science_student,
                receipt_number="STC-001",
                amount="200",
                paid_on=date(2026, 7, 2),
                method=FeePayment.Method.UPI,
            )

        self.assertEqual(first.receipt_number, "STC-001")
        self.assertEqual(FeePayment.objects.count(), 1)

    def test_receipt_number_can_be_reused_in_another_academic_year(self):
        receipt_number = "STC-001"
        record_fee_payment(
            user=self.faculty,
            student=self.math_student,
            receipt_number=receipt_number,
            amount="100",
            paid_on=date(2026, 7, 2),
            method=FeePayment.Method.CASH,
        )
        next_year = AcademicYear.objects.create(name="2027-28")
        next_group = ClassGroup.objects.create(
            academic_year=next_year,
            grade=9,
            medium=ClassGroup.Medium.GUJARATI,
        )
        next_student = Student.objects.create(
            full_name="Mira Shah",
            class_group=next_group,
            roll_number="11",
            enrolled_on=date(2027, 6, 1),
        )
        admin = User.objects.create_superuser(
            username="owner", email="owner@example.com", password="StrongPass123"
        )

        second = record_fee_payment(
            user=admin,
            student=next_student,
            receipt_number=receipt_number,
            amount="100",
            paid_on=date(2027, 7, 2),
            method=FeePayment.Method.CASH,
        )

        self.assertEqual(second.receipt_number, receipt_number)
        self.assertEqual(second.academic_year, next_year)
        self.assertEqual(FeePayment.objects.count(), 2)

    def test_early_payment_discount_applies_when_discounted_invoice_is_settled(self):
        FeeStructure.objects.create(
            offering=self.math_offering, period=self.period, amount=Decimal("1000")
        )
        FeeStructure.objects.create(
            offering=self.science_offering, period=self.period, amount=Decimal("800")
        )
        DiscountPolicy.objects.create(
            period=self.period,
            name="Early payment",
            kind=DiscountPolicy.Kind.FIXED,
            timing=DiscountPolicy.Timing.EARLY,
            value=Decimal("180"),
            payment_deadline=date(2026, 7, 20),
        )
        invoice = create_invoice(self.math_student, self.period)

        payment = record_fee_payment(
            user=self.faculty,
            student=self.math_student,
            invoice=invoice,
            receipt_number="EARLY-001",
            amount="1620",
            paid_on=date(2026, 7, 10),
            method=FeePayment.Method.UPI,
        )

        invoice.refresh_from_db()
        self.assertTrue(invoice.early_discount_applied)
        self.assertEqual(invoice.total_due, Decimal("1620"))
        self.assertEqual(invoice.status, Invoice.Status.PAID)
        self.assertEqual(payment.allocations.get().amount, Decimal("1620"))

    def test_faculty_cannot_record_payment_for_an_unassigned_student(self):
        with self.assertRaises(ValidationError):
            record_fee_payment(
                user=self.faculty,
                student=self.science_student,
                receipt_number="DENIED-001",
                amount="100",
                paid_on=date(2026, 7, 2),
                method=FeePayment.Method.CASH,
            )
        self.assertEqual(FeePayment.objects.count(), 0)

    def test_fee_structure_cannot_cross_academic_years(self):
        other_year = AcademicYear.objects.create(name="2027-28")
        other_period = BillingPeriod.objects.create(
            academic_year=other_year,
            name="Term 1",
            starts_on=date(2027, 6, 1),
            ends_on=date(2027, 10, 31),
            due_on=date(2027, 7, 31),
        )
        structure = FeeStructure(
            offering=self.math_offering,
            period=other_period,
            amount=Decimal("1000"),
        )

        with self.assertRaises(ValidationError):
            structure.full_clean()

    def test_faculty_cannot_generate_or_view_centre_invoices(self):
        self.client.login(username="maths", password="StrongPass123")

        self.assertEqual(
            self.client.get(reverse("invoice_list")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("invoice_generate")).status_code, 403
        )
