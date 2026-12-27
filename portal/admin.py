from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.shortcuts import redirect
from accounts.forms import FacultyAdminPasswordChangeForm, FacultyCreationForm
from .academic_setup import (
    create_default_academic_groups,
    create_default_subject_offerings,
)
from .models import (
    AcademicYear,
    Assessment,
    Attendance,
    BillingPeriod,
    ClassGroup,
    DiscountPolicy,
    FacultyAssignment,
    FeePayment,
    FeeStructure,
    Invoice,
    InvoiceLine,
    Mark,
    PaymentAllocation,
    Student,
    StudentFeeAdjustment,
    StudentEnrollment,
    StudentPhone,
    Subject,
    SubjectOffering,
    User,
)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = (
        "username",
        "email",
        "mobile_number",
        "first_name",
        "last_name",
        "role",
        "is_active",
        "must_change_password",
    )
    list_filter = ("role", "is_active", "must_change_password")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        (
            "Personal information",
            {"fields": ("first_name", "last_name", "email", "mobile_number")},
        ),
        (
            "Account access",
            {
                "fields": (
                    "role",
                    "is_active",
                    "must_change_password",
                    "date_joined",
                    "last_login",
                )
            },
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "first_name",
                    "last_name",
                    "email",
                    "password1",
                    "password2",
                ),
            },
        ),
    )
    add_form = FacultyCreationForm
    change_password_form = FacultyAdminPasswordChangeForm
    readonly_fields = ("role", "date_joined", "last_login")

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj and not obj.is_superuser:
            readonly.append("must_change_password")
        return readonly

    def has_delete_permission(self, request, obj=None):
        return bool(obj and not obj.is_superuser)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.role = User.Role.FACULTY
            obj.is_staff = False
            obj.is_superuser = False
            obj.must_change_password = True
        super().save_model(request, obj, form, change)


@admin.register(ClassGroup)
class ClassGroupAdmin(admin.ModelAdmin):
    list_display = ("academic_year", "grade", "medium", "stream", "section")
    list_filter = ("academic_year", "grade", "medium", "stream")
    search_fields = ("section", "academic_year__name")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        create_default_subject_offerings(obj)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ("name", "starts_on", "ends_on", "is_current")
    list_filter = ("is_current",)
    actions = ("create_default_groups",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            create_default_academic_groups(obj)

    @admin.action(description="Create default class groups and subjects")
    def create_default_groups(self, request, queryset):
        for academic_year in queryset:
            create_default_academic_groups(academic_year)


@admin.register(SubjectOffering)
class SubjectOfferingAdmin(admin.ModelAdmin):
    list_display = ("class_group", "subject")
    list_filter = ("class_group__academic_year", "class_group__grade", "subject")
    search_fields = ("subject__name",)
    autocomplete_fields = ("class_group", "subject")


@admin.register(FacultyAssignment)
class FacultyAssignmentAdmin(admin.ModelAdmin):
    list_display = ("faculty", "offering")
    list_filter = (
        "offering__class_group__grade",
        "offering__class_group__medium",
        "offering__subject",
    )
    search_fields = ("faculty__username", "offering__subject__name")
    autocomplete_fields = ("faculty", "offering")


class StudentPhoneInline(admin.TabularInline):
    model = StudentPhone
    extra = 1


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("full_name", "class_group", "roll_number", "phone", "is_active")
    list_filter = ("class_group__grade", "class_group__medium", "is_active")
    search_fields = ("full_name", "roll_number", "phone", "guardian_name")
    inlines = (StudentPhoneInline,)

    def add_view(self, request, form_url="", extra_context=None):
        return redirect("student_create")

    def change_view(self, request, object_id, form_url="", extra_context=None):
        return redirect("student_edit", student_id=object_id)


@admin.register(StudentEnrollment)
class StudentEnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "offering")
    list_filter = ("offering__class_group__grade", "offering__subject")
    search_fields = ("student__full_name", "student__roll_number")
    autocomplete_fields = ("student", "offering")


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ("title", "offering", "held_on", "max_marks")
    list_filter = ("offering__class_group__grade", "offering__subject")
    search_fields = ("title",)


@admin.register(Mark)
class MarkAdmin(admin.ModelAdmin):
    list_display = ("assessment", "student", "score")
    list_filter = ("assessment__offering__subject",)
    search_fields = ("student__full_name", "student__roll_number")


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("date", "offering", "student", "status")
    list_filter = ("date", "status", "offering__subject")
    search_fields = ("student__full_name", "student__roll_number")


@admin.register(FeePayment)
class FeePaymentAdmin(admin.ModelAdmin):
    list_display = (
        "receipt_number",
        "academic_year",
        "student",
        "amount",
        "paid_on",
        "method",
    )
    list_filter = ("paid_on", "method")
    search_fields = ("receipt_number", "student__full_name", "student__roll_number")
    readonly_fields = ("receipt_number", "recorded_by")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BillingPeriod)
class BillingPeriodAdmin(admin.ModelAdmin):
    list_display = ("name", "academic_year", "starts_on", "ends_on", "due_on")
    list_filter = ("academic_year",)
    search_fields = ("name", "academic_year__name")


@admin.register(FeeStructure)
class FeeStructureAdmin(admin.ModelAdmin):
    list_display = ("period", "offering", "amount")
    list_filter = ("period", "offering__class_group__grade")
    autocomplete_fields = ("offering", "period")


@admin.register(DiscountPolicy)
class DiscountPolicyAdmin(admin.ModelAdmin):
    list_display = ("name", "period", "timing", "kind", "value", "is_active")
    list_filter = ("period", "timing", "kind", "is_active")


@admin.register(StudentFeeAdjustment)
class StudentFeeAdjustmentAdmin(admin.ModelAdmin):
    list_display = ("student", "period", "amount", "reason", "created_by", "created_at")
    list_filter = ("period",)
    search_fields = ("student__full_name", "reason")
    readonly_fields = ("created_by", "created_at")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "student", "period", "total_due", "status")
    list_filter = ("period", "status")
    search_fields = ("number", "student__full_name")
    readonly_fields = (
        "number",
        "issued_on",
        "subtotal",
        "standard_discount",
        "adjustment_total",
        "early_discount_amount",
        "total_due",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method == "GET"

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(field.name for field in self.model._meta.fields)
        return self.readonly_fields

@admin.register(InvoiceLine)
class InvoiceLineAdmin(admin.ModelAdmin):
    list_display = ("invoice", "kind", "description", "amount")
    list_filter = ("kind",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method == "GET"

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentAllocation)
class PaymentAllocationAdmin(admin.ModelAdmin):
    list_display = ("payment", "invoice", "amount")
    autocomplete_fields = ("payment", "invoice")


