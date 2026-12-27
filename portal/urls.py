from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("admin-dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("faculty/", views.faculty_list, name="faculty_list"),
    path("faculty/add/", views.faculty_create, name="faculty_create"),
    path(
        "faculty/subject-options/",
        views.faculty_subject_options,
        name="faculty_subject_options",
    ),
    path("faculty/<int:faculty_id>/edit/", views.faculty_edit, name="faculty_edit"),
    path(
        "faculty/<int:faculty_id>/delete/",
        views.faculty_delete,
        name="faculty_delete",
    ),
    path("faculty-dashboard/", views.faculty_dashboard, name="faculty_dashboard"),
    path("reports/", views.admin_reports, name="admin_reports"),
    path("students/", views.student_list, name="student_list"),
    path("students/add/", views.student_create, name="student_create"),
    path(
        "students/subject-options/",
        views.student_subject_options,
        name="student_subject_options",
    ),
    path("students/<int:student_id>/edit/", views.student_edit, name="student_edit"),
    path("students/<int:student_id>/delete/", views.student_delete, name="student_delete"),
    path("assessments/", views.assessment_list, name="assessment_list"),
    path("assessments/add/", views.assessment_create, name="assessment_create"),
    path("marks/", views.mark_list, name="mark_list"),
    path("marks/add/", views.mark_create, name="mark_create"),
    path("marks/<int:mark_id>/edit/", views.mark_edit, name="mark_edit"),
    path("attendance/", views.attendance_list, name="attendance_list"),
    path("attendance/add/", views.attendance_create, name="attendance_create"),
    path("fees/", views.fee_list, name="fee_list"),
    path("fees/add/", views.fee_create, name="fee_create"),
    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/generate/", views.invoice_generate, name="invoice_generate"),
]
