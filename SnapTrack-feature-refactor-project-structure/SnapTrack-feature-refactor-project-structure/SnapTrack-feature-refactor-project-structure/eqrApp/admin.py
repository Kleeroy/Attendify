from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from .models import (
    Member, 
    Attendance, 
    ClassSession, 
    Subject, 
    Section, 
    StudentParent, 
    ParentStudentRelationship,
    QRCode
)


# ============= SUBJECT ADMIN =============
@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'teacher', 'created_at']
    list_filter = ['teacher', 'created_at']
    search_fields = ['name', 'code', 'description']
    ordering = ['name']
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(teacher=request.user)


# ============= SECTION ADMIN =============
@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ['name', 'year_level', 'teacher', 'student_count', 'created_at']
    list_filter = ['teacher', 'year_level', 'created_at']
    search_fields = ['name', 'year_level']
    filter_horizontal = ['subjects']
    ordering = ['name']
    
    def student_count(self, obj):
        return obj.get_student_count()
    student_count.short_description = 'Students'
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(teacher=request.user)


# ============= MEMBER (STUDENT) ADMIN =============
@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ['member_id', 'first_name', 'last_name', 'section', 'email', 'date_created']
    list_filter = ['section', 'date_created']
    search_fields = ['member_id', 'first_name', 'last_name', 'email']
    ordering = ['last_name', 'first_name']
    readonly_fields = ['date_created', 'updated_at', 'temp_password', 'password_generated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('member_id', 'first_name', 'last_name', 'email')
        }),
        ('Academic Info', {
            'fields': ('section',)
        }),
        ('Contact Information', {
            'fields': ('date_of_birth', 'contact_number', 'address', 'avatar')
        }),
        ('Account Information', {
            'fields': ('user', 'temp_password', 'password_generated_at'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('date_created', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


# ============= CLASS SESSION ADMIN =============
@admin.register(ClassSession)
class ClassSessionAdmin(admin.ModelAdmin):
    list_display = ['get_session_name', 'subject', 'section', 'teacher', 'date', 'start_time', 'attendance_rate']
    list_filter = ['subject', 'section', 'teacher', 'date']
    search_fields = ['subject__name', 'section__name', 'description']
    date_hierarchy = 'date'
    ordering = ['-date', '-start_time']
    readonly_fields = ['created_at', 'created_by']
    
    fieldsets = (
        ('Session Details', {
            'fields': ('subject', 'section', 'teacher')
        }),
        ('Schedule', {
            'fields': ('date', 'start_time', 'end_time')
        }),
        ('Additional Info', {
            'fields': ('description',)
        }),
        ('Metadata', {
            'fields': ('created_at', 'created_by'),
            'classes': ('collapse',)
        }),
    )
    
    def get_session_name(self, obj):
        return f"{obj.subject.name} - {obj.section.name}"
    get_session_name.short_description = 'Session'
    
    def attendance_rate(self, obj):
        return f"{obj.get_attendance_rate()}%"
    attendance_rate.short_description = 'Attendance Rate'
    
    def save_model(self, request, obj, form, change):
        if not change:  # If creating new object
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(teacher=request.user)


# ============= ATTENDANCE ADMIN =============
@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ['member', 'get_session', 'status', 'timestamp', 'get_formatted_time']
    list_filter = ['status', 'class_session__subject', 'class_session__section', 'timestamp']
    search_fields = ['member__first_name', 'member__last_name', 'member__member_id']
    date_hierarchy = 'timestamp'
    ordering = ['-timestamp']
    readonly_fields = ['timestamp']
    
    fieldsets = (
        ('Attendance Info', {
            'fields': ('class_session', 'member', 'status', 'timestamp')
        }),
        ('Notes', {
            'fields': ('remarks',),
            'classes': ('collapse',)
        }),
    )
    
    def get_session(self, obj):
        return f"{obj.class_session.subject.name} - {obj.class_session.section.name}"
    get_session.short_description = 'Session'
    
    def get_formatted_time(self, obj):
        return obj.get_formatted_time()
    get_formatted_time.short_description = 'Time'


# ============= PARENT ADMIN =============
@admin.register(StudentParent)
class StudentParentAdmin(admin.ModelAdmin):
    list_display = ['get_full_name', 'get_username', 'get_email', 'contact_number', 'children_count', 'created_at']
    search_fields = ['user__first_name', 'user__last_name', 'user__username', 'user__email']
    ordering = ['user__last_name', 'user__first_name']
    readonly_fields = ['created_at']
    
    fieldsets = (
        ('User Account', {
            'fields': ('user',)
        }),
        ('Contact Information', {
            'fields': ('contact_number', 'address')
        }),
        ('Metadata', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )
    
    def get_full_name(self, obj):
        return obj.get_full_name()
    get_full_name.short_description = 'Name'
    
    def get_username(self, obj):
        return obj.user.username
    get_username.short_description = 'Username'
    
    def get_email(self, obj):
        return obj.user.email
    get_email.short_description = 'Email'
    
    def children_count(self, obj):
        return obj.children.count()
    children_count.short_description = 'Children'


# ============= PARENT-STUDENT RELATIONSHIP ADMIN =============
@admin.register(ParentStudentRelationship)
class ParentStudentRelationshipAdmin(admin.ModelAdmin):
    list_display = ['parent', 'student', 'relationship', 'created_at']
    list_filter = ['relationship', 'created_at']
    search_fields = ['parent__user__first_name', 'parent__user__last_name', 
                     'student__first_name', 'student__last_name', 'student__member_id']
    ordering = ['-created_at']
    readonly_fields = ['created_at']


# ============= QR CODE ADMIN =============
@admin.register(QRCode)
class QRCodeAdmin(admin.ModelAdmin):
    list_display = ['member', 'get_session', 'created_at', 'updated_at']
    list_filter = ['class_session__subject', 'class_session__section', 'created_at']
    search_fields = ['member__first_name', 'member__last_name', 'member__member_id']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    readonly_fields = ['created_at', 'updated_at', 'encrypted_data']
    
    fieldsets = (
        ('QR Code Info', {
            'fields': ('member', 'class_session')
        }),
        ('Data', {
            'fields': ('encrypted_data', 'qr_image'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def get_session(self, obj):
        if obj.class_session:
            return f"{obj.class_session.subject.name} - {obj.class_session.section.name}"
        return "No session"
    get_session.short_description = 'Session'


# ============= CUSTOMIZE ADMIN SITE =============
admin.site.site_header = "SnapTrack Administration"
admin.site.site_title = "SnapTrack Admin Portal"
admin.site.index_title = "Welcome to SnapTrack Administration"