from django.urls import path
from . import views

app_name = 'eqrApp'

urlpatterns = [
    # ============= AUTHENTICATION =============
    path('login/', views.custom_login, name='login'),
    path('logout/', views.custom_logout, name='logout'),
    
    # ============= MAIN DASHBOARDS =============
    path('', views.home, name='home'),  # Redirects to appropriate dashboard
    path('teacher/', views.teacher_dashboard, name='teacher_dashboard'),
    path('student/', views.student_dashboard, name='student_dashboard'),
    path('parent/', views.parent_dashboard, name='parent_dashboard'),
    
    # Legacy compatibility
    path('attendee/', views.attendee_dashboard, name='attendee_dashboard'),
    
    # ============= CLASS SESSION MANAGEMENT =============
    path('sessions/create/', views.create_class_session, name='create_class_session'),
    path('sessions/', views.session_list, name='session_list'),
    path('sessions/<int:pk>/', views.session_detail, name='session_detail'),
    path('sessions/<int:pk>/delete/', views.delete_session, name='delete_session'),
    path('sessions/<int:session_id>/stats/', views.session_attendance_stats, name='session_attendance_stats'),
    path('sessions/<int:session_id>/export/', views.export_csv, name='export_csv'),
    
    # ============= ATTENDANCE MANAGEMENT =============
    path('sessions/<int:session_id>/attendance/bulk/', views.bulk_edit_attendance, name='bulk_edit_attendance'),
    path('sessions/<int:session_id>/attendance/save/', views.save_bulk_attendance, name='save_bulk_attendance'),
    
    # ============= QR CODE MANAGEMENT =============
    path('sessions/<int:session_id>/qr/generate/', views.generate_session_qr, name='generate_session_qr'),
    path('sessions/<int:session_id>/qr/my/', views.get_member_session_qr, name='get_member_session_qr'),
    
    # ============= STUDENT (MEMBER) MANAGEMENT =============
    path('members/', views.member_list, name='member_list'),
    path('members/add/', views.manage_member, name='add_member'),
    path('members/<str:member_id>/edit/', views.manage_member, name='edit_member'),
    path('members/<str:member_id>/delete/', views.delete_member, name='delete_member'),
    path('members/<str:member_id>/get/', views.get_member, name='get_member'),
    path('members/<str:member_id>/update/', views.update_member, name='update_member'),
    path('members/mass-delete/', views.mass_delete_members, name='mass_delete_members'),
    
    # ============= SUBJECT MANAGEMENT =============
    path('subjects/', views.manage_subjects, name='manage_subjects'),
    path('subjects/<int:subject_id>/delete/', views.delete_subject, name='delete_subject'),
    
    # ============= SECTION MANAGEMENT =============
    path('sections/', views.manage_sections, name='manage_sections'),
    path('sections/<int:section_id>/delete/', views.delete_section, name='delete_section'),
    
    # ============= PARENT MANAGEMENT =============
    path('parents/', views.manage_parents, name='manage_parents'),
    path('parents/create/', views.create_parent_account, name='create_parent_account'),
    path('parents/<int:parent_id>/delete/', views.delete_parent, name='delete_parent'),
    path('parents/assign-student/', views.assign_student_to_parent, name='assign_student_to_parent'),
    path('parents/remove-student/', views.remove_student_from_parent, name='remove_student_from_parent'),
    
    # ============= LEGACY COMPATIBILITY REDIRECTS =============
    # Old event URLs redirect to new session URLs
    path('events/', views.event_list, name='event_list'),
    path('events/create/', views.create_event, name='create_event'),
    path('events/<int:pk>/', views.event_detail, name='event_detail'),
    path('events/<int:pk>/delete/', views.delete_event, name='delete_event'),
    path('events/<int:event_id>/export/', views.export_csv, name='event_export_csv'),
    path('events/<int:event_id>/qr/generate/', views.generate_event_qr, name='generate_event_qr'),
    path('events/<int:event_id>/qr/my/', views.get_member_event_qr, name='get_member_event_qr'),
    path('events/<int:event_id>/attendance/bulk/', views.bulk_edit_attendance, name='event_bulk_edit_attendance'),
    path('events/<int:event_id>/attendance/save/', views.save_bulk_attendance, name='event_save_bulk_attendance'),
    path('events/<int:event_id>/stats/', views.event_attendance_stats, name='event_attendance_stats'),
]