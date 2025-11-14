from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import logout, authenticate, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import JsonResponse, HttpResponse, HttpResponseBadRequest
from django.views.decorators.http import require_http_methods
from django.core.exceptions import PermissionDenied, ValidationError
from .models import ClassSession, Member, Attendance, QRCode, Subject, Section, StudentParent
from .forms import ClassSessionForm, MemberForm, AttendanceForm, SubjectForm, SectionForm
import qrcode
import io
import os
from django.conf import settings
from django.contrib.auth.hashers import make_password
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from django.db.models import Count, Q
from django.utils import timezone
from datetime import timedelta
import random
import string
from django.db import transaction, IntegrityError
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect
from django.utils import timezone
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import authenticate, login
from django.shortcuts import render, redirect
from django.urls import reverse
from django.core.exceptions import ValidationError
import json
from io import BytesIO
from django.core.files.base import ContentFile
import base64
from PIL import Image
from .utils.crypto import encrypt_qr_data, decrypt_qr_data, verify_qr_data
import csv
import re
from .models import (
    ClassSession, 
    Member, 
    Attendance, 
    QRCode, 
    Subject, 
    Section, 
    StudentParent,
    ParentStudentRelationship
)

def sanitize_filename(name):
    return re.sub(r'[^A-Za-z0-9_-]', '_', name)

def export_csv(request, session_id):
    """Export attendance for a specific class session"""
    try:
        session = get_object_or_404(ClassSession, pk=session_id)
        safe_session_name = sanitize_filename(f"{session.subject.name}_{session.section.name}_{session.date}")
        
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{safe_session_name}_attendance.csv"'

        writer = csv.writer(response)
        writer.writerow(['Subject', 'Section', 'Date', 'Student Number', 'Student Name', 'Timestamp', 'Status'])

        for obj in Attendance.objects.filter(class_session=session).select_related('member'):
            writer.writerow([
                session.subject.name,
                session.section.name,
                session.date.strftime('%Y-%m-%d'),
                obj.member.member_id,
                f"{obj.member.first_name} {obj.member.last_name}",
                obj.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                obj.get_status_display()
            ])

        return response
    except Exception as e:
        messages.error(request, f'Error exporting attendance: {str(e)}')
        return redirect('eqrApp:teacher_dashboard')

# Custom decorators for user role checks
def teacher_required(view_func):
    """Decorator to ensure only teachers can access"""
    def check_teacher(user):
        return user.is_authenticated and user.is_staff
    return user_passes_test(check_teacher, login_url='eqrApp:student_dashboard')(view_func)

def parent_required(view_func):
    """Decorator to ensure only parents can access"""
    def check_parent(user):
        if not user.is_authenticated:
            return False
        return StudentParent.objects.filter(user=user).exists()
    return user_passes_test(check_parent, login_url='eqrApp:login')(view_func)

from django.views.decorators.csrf import csrf_protect

@csrf_protect
def custom_login(request):
    """Handle login for teachers, students, and parents"""
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect('eqrApp:teacher_dashboard')
        elif StudentParent.objects.filter(user=request.user).exists():
            return redirect('eqrApp:parent_dashboard')
        else:
            return redirect('eqrApp:student_dashboard')
    
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        
        if not username or not password:
            messages.error(request, 'Please enter both username and password')
            return render(request, 'myloginpage.html', {'next': request.POST.get('next', '')})
        
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            login(request, user)
            next_url = request.POST.get('next', '')
            if next_url:
                return redirect(next_url)
            
            if user.is_staff:
                return redirect('eqrApp:teacher_dashboard')
            elif StudentParent.objects.filter(user=user).exists():
                return redirect('eqrApp:parent_dashboard')
            else:
                return redirect('eqrApp:student_dashboard')
        else:
            messages.error(request, 'Invalid username or password')
            return render(request, 'myloginpage.html', {'next': request.POST.get('next', '')})
    
    next_param = request.GET.get('next', '')
    return render(request, 'myloginpage.html', {'next': next_param})

def custom_logout(request):
    logout(request)
    messages.success(request, 'You have been logged out successfully')
    return redirect('eqrApp:login')

# ============= STUDENT DASHBOARD =============
@login_required
def student_dashboard(request):
    """Dashboard for students to view their class sessions and attendance"""
    if request.user.is_staff:
        return redirect('eqrApp:teacher_dashboard')
    
    if StudentParent.objects.filter(user=request.user).exists():
        return redirect('eqrApp:parent_dashboard')
    
    try:
        member = Member.objects.get(member_id=request.user.username)
    except Member.DoesNotExist:
        logout(request)
        messages.error(request, "Student account not found. Please contact your teacher.")
        return redirect('eqrApp:login')

    selected_session = None
    selected_session_qr = None
    session_id = request.GET.get('session_id')
    
    if session_id:
        try:
            selected_session = ClassSession.objects.get(id=session_id)
            try:
                selected_session_qr = QRCode.objects.get(member=member, class_session=selected_session)
            except QRCode.DoesNotExist:
                selected_session_qr = None
        except ClassSession.DoesNotExist:
            messages.warning(request, "Selected session not found")
    
    today = timezone.now().date()
    
    upcoming_sessions = ClassSession.objects.filter(
        section=member.section,
        date__gte=today
    ).exclude(
        attendance_set__member=member,
        attendance_set__status__in=['present', 'late']
    ).select_related('subject', 'section').order_by('date', 'start_time')[:10]
    
    attendance_history = Attendance.objects.filter(
        member=member
    ).select_related('class_session__subject', 'class_session__section').order_by('-class_session__date', '-timestamp')[:10]
    
    total_sessions = Attendance.objects.filter(member=member).count()
    present_count = Attendance.objects.filter(member=member, status='present').count()
    late_count = Attendance.objects.filter(member=member, status='late').count()
    absent_count = Attendance.objects.filter(member=member, status='absent').count()
    
    attendance_rate = round((present_count / total_sessions) * 100) if total_sessions > 0 else 0
    
    context = {
        'member': member,
        'selected_session_qr': selected_session_qr,
        'selected_session': selected_session,
        'upcoming_sessions': upcoming_sessions,
        'attendance_history': attendance_history,
        'total_sessions': total_sessions,
        'present_count': present_count,
        'late_count': late_count,
        'absent_count': absent_count,
        'attendance_rate': attendance_rate,
        'page_title': 'Student Dashboard'
    }
    
    return render(request, 'student_dashboard.html', context)

# ============= TEACHER DASHBOARD =============
@login_required
@teacher_required
def teacher_dashboard(request):
    """Dashboard for teachers to manage class sessions"""
    today = timezone.now().date()
    
    todays_sessions = ClassSession.objects.filter(
        date=today,
        teacher=request.user
    ).select_related('subject', 'section').order_by('start_time')
    
    upcoming_sessions = ClassSession.objects.filter(
        date__gt=today,
        teacher=request.user
    ).select_related('subject', 'section').order_by('date', 'start_time')[:5]
    
    recent_sessions = ClassSession.objects.filter(
        teacher=request.user
    ).select_related('subject', 'section').order_by('-date', '-start_time')[:5]
    
    total_students = Member.objects.filter(section__teacher=request.user).count()
    total_sessions = ClassSession.objects.filter(teacher=request.user).count()
    total_subjects = Subject.objects.filter(teacher=request.user).count()
    total_sections = Section.objects.filter(teacher=request.user).count()
    
    if recent_sessions:
        latest_session = recent_sessions[0]
        session_students = Member.objects.filter(section=latest_session.section).count()
        present_count = Attendance.objects.filter(class_session=latest_session, status='present').count()
        late_count = Attendance.objects.filter(class_session=latest_session, status='late').count()
        absent_count = session_students - present_count - late_count
    else:
        present_count = late_count = absent_count = 0
    
    context = {
        'page_title': 'Teacher Dashboard',
        'todays_sessions': todays_sessions,
        'upcoming_sessions': upcoming_sessions,
        'recent_sessions': recent_sessions,
        'total_students': total_students,
        'total_sessions': total_sessions,
        'total_subjects': total_subjects,
        'total_sections': total_sections,
        'present_count': present_count,
        'late_count': late_count,
        'absent_count': absent_count,
    }
    return render(request, 'teacher_dashboard.html', context)

# ============= PARENT DASHBOARD =============
@login_required
@parent_required
def parent_dashboard(request):
    """Dashboard for parents to view their children's attendance"""
    try:
        parent = get_object_or_404(StudentParent, user=request.user)
        children = parent.children.all()
        
        selected_child_id = request.GET.get('child_id')
        if selected_child_id:
            try:
                selected_child = children.get(member_id=selected_child_id)
            except Member.DoesNotExist:
                selected_child = children.first() if children.exists() else None
                messages.warning(request, "Selected child not found")
        else:
            selected_child = children.first() if children.exists() else None
        
        if selected_child:
            attendance_history = Attendance.objects.filter(
                member=selected_child
            ).select_related('class_session__subject', 'class_session__section').order_by('-class_session__date', '-timestamp')[:20]
            
            total_sessions = Attendance.objects.filter(member=selected_child).count()
            present_count = Attendance.objects.filter(member=selected_child, status='present').count()
            late_count = Attendance.objects.filter(member=selected_child, status='late').count()
            absent_count = Attendance.objects.filter(member=selected_child, status='absent').count()
            
            attendance_rate = round((present_count / total_sessions) * 100) if total_sessions > 0 else 0
            
            subject_stats = []
            for subject in Subject.objects.filter(sections__members=selected_child).distinct():
                subject_total = Attendance.objects.filter(
                    member=selected_child,
                    class_session__subject=subject
                ).count()
                subject_present = Attendance.objects.filter(
                    member=selected_child,
                    class_session__subject=subject,
                    status='present'
                ).count()
                subject_rate = round((subject_present / subject_total) * 100) if subject_total > 0 else 0
                
                subject_stats.append({
                    'subject': subject,
                    'total': subject_total,
                    'present': subject_present,
                    'rate': subject_rate
                })
        else:
            attendance_history = []
            total_sessions = present_count = late_count = absent_count = attendance_rate = 0
            subject_stats = []
        
        context = {
            'page_title': 'Parent Dashboard',
            'parent': parent,
            'children': children,
            'selected_child': selected_child,
            'attendance_history': attendance_history,
            'total_sessions': total_sessions,
            'present_count': present_count,
            'late_count': late_count,
            'absent_count': absent_count,
            'attendance_rate': attendance_rate,
            'subject_stats': subject_stats,
        }
        
        return render(request, 'parent_dashboard.html', context)
    except Exception as e:
        messages.error(request, f'Error loading dashboard: {str(e)}')
        return redirect('eqrApp:login')

# ============= CLASS SESSION MANAGEMENT =============
@login_required
@teacher_required
@require_http_methods(["GET", "POST"])
def create_class_session(request):
    """Create a new class session"""
    if request.method == 'POST':
        form = ClassSessionForm(request.POST, teacher=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    session = form.save(commit=False)
                    session.teacher = request.user
                    session.created_by = request.user
                    session.save()
                    
                    # Auto-generate QR codes for all students in the section
                    members = Member.objects.filter(section=session.section)
                    qr_count = 0
                    
                    for member in members:
                        qr_data = {
                            'session_id': session.id,
                            'member_id': member.member_id,
                            'subject': session.subject.name,
                            'section': session.section.name,
                            'date': session.date.strftime('%Y-%m-%d'),
                            'start_time': session.start_time.strftime('%H:%M') if session.start_time else None,
                            'end_time': session.end_time.strftime('%H:%M') if session.end_time else None,
                            'timestamp': timezone.now().isoformat(),
                        }
                        
                        encrypted_data = encrypt_qr_data(qr_data)
                        if encrypted_data:
                            QRCode.objects.update_or_create(
                                member=member,
                                class_session=session,
                                defaults={'encrypted_data': encrypted_data}
                            )
                            qr_count += 1
                    
                    messages.success(request, 
                        f'Class session for {session.subject.name} - {session.section.name} created successfully! '
                        f'Generated QR codes for {qr_count} students.')
                    
                    return redirect('eqrApp:session_detail', pk=session.pk)
                    
            except IntegrityError as e:
                messages.error(request, 'A session with these details already exists. Please check your entries.')
            except Exception as e:
                messages.error(request, f'Error creating session: {str(e)}')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = ClassSessionForm(teacher=request.user)
    
    return render(request, 'create_session.html', {
        'form': form,
        'page_title': 'Create Class Session'
    })

@login_required
def session_detail(request, pk):
    """View details and manage attendance for a class session"""
    try:
        session = get_object_or_404(ClassSession, pk=pk)
        
        # Check permissions
        if not request.user.is_staff and request.user != session.teacher:
            messages.error(request, "You don't have permission to view this session")
            return redirect('eqrApp:student_dashboard')
        
        section_students = Member.objects.filter(section=session.section).order_by('last_name', 'first_name')
        attendances = Attendance.objects.filter(
            class_session=session
        ).select_related('member').order_by('-timestamp')
        
        total_students = section_students.count()
        present_count = Attendance.objects.filter(class_session=session, status='present').count()
        late_count = Attendance.objects.filter(class_session=session, status='late').count()
        absent_count = total_students - present_count - late_count
        
        present_percentage = round((present_count / total_students) * 100) if total_students > 0 else 0
        late_percentage = round((late_count / total_students) * 100) if total_students > 0 else 0
        absent_percentage = round((absent_count / total_students) * 100) if total_students > 0 else 0
        
        # Handle QR code scanning
        if request.method == 'POST':
            scan_data = request.POST.get('scan_data', '').strip()
            
            if not scan_data:
                return JsonResponse({
                    'status': 'error',
                    'message': 'No QR code data received'
                }, status=400)
            
            try:
                # Process encrypted QR data
                if scan_data.startswith('EQR1:'):
                    decrypted_data = decrypt_qr_data(scan_data)
                    
                    if not decrypted_data:
                        return JsonResponse({
                            'status': 'error', 
                            'message': 'Invalid or corrupted QR code. Please generate a new one.'
                        }, status=400)
                    
                    member_id = decrypted_data.get('member_id')
                    session_id_from_qr = decrypted_data.get('session_id')
                    
                    if not member_id:
                        return JsonResponse({
                            'status': 'error', 
                            'message': 'Invalid QR code: Missing student ID'
                        }, status=400)
                    
                    if not session_id_from_qr:
                        return JsonResponse({
                            'status': 'error', 
                            'message': 'Invalid QR code: Missing session ID'
                        }, status=400)
                    
                    try:
                        session_id_from_qr = int(session_id_from_qr)
                    except (ValueError, TypeError):
                        return JsonResponse({
                            'status': 'error', 
                            'message': 'Invalid QR code format'
                        }, status=400)
                    
                    if session_id_from_qr != session.id:
                        return JsonResponse({
                            'status': 'error', 
                            'message': f'This QR code is for a different class session'
                        }, status=400)
                    
                    try:
                        member = Member.objects.get(member_id=member_id)
                    except Member.DoesNotExist:
                        return JsonResponse({
                            'status': 'error', 
                            'message': f'Student with ID {member_id} not found'
                        }, status=400)
                    
                    if member.section != session.section:
                        return JsonResponse({
                            'status': 'error',
                            'message': f'{member.get_full_name()} is not enrolled in {session.section.name}'
                        }, status=400)
                    
                    # Calculate attendance status
                    arrival_time = timezone.now()
                    calculated_status = 'present'
                    
                    if session.start_time:
                        from django.utils.timezone import make_aware
                        from datetime import datetime
                        
                        session_start = make_aware(datetime.combine(session.date, session.start_time))
                        time_difference = (arrival_time - session_start).total_seconds() / 60
                        
                        if time_difference <= 10:
                            calculated_status = 'present'
                        else:
                            calculated_status = 'late'
                    
                    # Create or update attendance
                    attendance, created = Attendance.objects.update_or_create(
                        class_session=session,
                        member=member,
                        defaults={
                            'status': calculated_status,
                            'timestamp': arrival_time
                        }
                    )
                    
                    action = "recorded" if created else "updated"
                    
                    return JsonResponse({
                        'status': 'success',
                        'message': f'Attendance {action} for {member.get_full_name()} - {attendance.get_status_display()}'
                    })
                    
                else:
                    # Fallback for legacy format
                    try:
                        qr_data = json.loads(scan_data)
                        member_id = qr_data.get('member_id')
                        session_id_from_qr = qr_data.get('session_id')
                        
                        if not member_id or not session_id_from_qr:
                            return JsonResponse({
                                'status': 'error', 
                                'message': 'Invalid QR code format'
                            }, status=400)
                        
                        if int(session_id_from_qr) != session.id:
                            return JsonResponse({
                                'status': 'error', 
                                'message': 'This QR code is for a different session'
                            }, status=400)
                        
                        member = Member.objects.get(member_id=member_id)
                        
                        if member.section != session.section:
                            return JsonResponse({
                                'status': 'error',
                                'message': f'{member.get_full_name()} is not enrolled in this section'
                            }, status=400)
                        
                        arrival_time = timezone.now()
                        calculated_status = 'present'
                        
                        if session.start_time:
                            from django.utils.timezone import make_aware
                            from datetime import datetime
                            
                            session_start = make_aware(datetime.combine(session.date, session.start_time))
                            time_difference = (arrival_time - session_start).total_seconds() / 60
                            
                            if time_difference <= 10:
                                calculated_status = 'present'
                            else:
                                calculated_status = 'late'
                        
                        attendance, created = Attendance.objects.update_or_create(
                            class_session=session,
                            member=member,
                            defaults={
                                'status': calculated_status,
                                'timestamp': arrival_time
                            }
                        )
                        
                        action = "recorded" if created else "updated"
                        
                        return JsonResponse({
                            'status': 'success',
                            'message': f'Attendance {action} for {member.get_full_name()} - {attendance.get_status_display()}'
                        })
                        
                    except (json.JSONDecodeError, Member.DoesNotExist, KeyError, ValueError):
                        return JsonResponse({
                            'status': 'error', 
                            'message': 'Invalid QR code format'
                        }, status=400)
                        
            except Exception as e:
                return JsonResponse({
                    'status': 'error', 
                    'message': f'Error processing QR code. Please try again.'
                }, status=500)
        
        # GET request
        context = {
            'session': session,
            'attendances': attendances,
            'section_students': section_students,
            'page_title': f'{session.subject.name} - {session.section.name}',
            'present_count': present_count,
            'late_count': late_count,
            'absent_count': absent_count,
            'total_students': total_students,
            'present_percentage': present_percentage,
            'late_percentage': late_percentage,
            'absent_percentage': absent_percentage,
        }
        
        return render(request, 'session_detail.html', context)
        
    except Exception as e:
        messages.error(request, f'Error loading session: {str(e)}')
        return redirect('eqrApp:teacher_dashboard')

@login_required
@teacher_required
def session_list(request):
    """List all class sessions for the teacher"""
    sort_by = request.GET.get('sort', 'date')
    filter_subject = request.GET.get('subject', '')
    filter_section = request.GET.get('section', '')
    
    sessions = ClassSession.objects.filter(teacher=request.user).select_related('subject', 'section')
    
    if filter_subject:
        sessions = sessions.filter(subject_id=filter_subject)
    if filter_section:
        sessions = sessions.filter(section_id=filter_section)
    
    if sort_by == 'subject':
        sessions = sessions.order_by('subject__name', 'date', 'start_time')
    elif sort_by == 'section':
        sessions = sessions.order_by('section__name', 'date', 'start_time')
    else:
        sessions = sessions.order_by('-date', '-start_time')
    
    subjects = Subject.objects.filter(teacher=request.user)
    sections = Section.objects.filter(teacher=request.user)
    
    return render(request, 'session_list.html', {
        'sessions': sessions,
        'subjects': subjects,
        'sections': sections,
        'page_title': 'All Class Sessions',
        'current_sort': sort_by,
        'filter_subject': filter_subject,
        'filter_section': filter_section,
    })

# ============= MEMBER/STUDENT MANAGEMENT =============
@login_required
@teacher_required
def member_list(request):
    """List all students managed by the teacher"""
    sort_by = request.GET.get('sort', 'name')
    filter_section = request.GET.get('section', '')
    
    members = Member.objects.filter(
        section__teacher=request.user
    ).annotate(
        attendance_count=Count('attendance')
    ).select_related('section')
    
    if filter_section:
        members = members.filter(section_id=filter_section)
    
    if sort_by == 'id':
        members = members.order_by('member_id')
    elif sort_by == 'section':
        members = members.order_by('section__name', 'last_name', 'first_name')
    else:
        members = members.order_by('last_name', 'first_name')
    
    sections = Section.objects.filter(teacher=request.user)
    
    return render(request, 'member_list.html', {
        'members': members,
        'sections': sections,
        'page_title': 'Student Directory',
        'current_sort': sort_by,
        'filter_section': filter_section,
    })

@login_required
@teacher_required
def manage_member(request, member_id=None):
    """Add or edit a student"""
    if member_id:
        member = get_object_or_404(Member, member_id=member_id)
        if member.section and member.section.teacher != request.user:
            messages.error(request, "You don't have permission to edit this student")
            return redirect('eqrApp:member_list')
        action = 'Edit'
    else:
        member = None
        action = 'Add'
    
    if request.method == 'POST':
        form = MemberForm(request.POST, request.FILES, instance=member, teacher=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    member = form.save(commit=False)
                    if form.cleaned_data['email'] == "":
                        member.email = None
                    
                    member.save()
                    
                    if not member.user and form.cleaned_data.get('create_account'):
                        try:
                            password = member.create_user_account()
                            if action == 'Add':
                                messages.success(request, 
                                    f'Student {member.get_full_name()} created successfully! '
                                    f'Login: {member.member_id} | Password: {password}')
                            else:
                                messages.success(request, 'Student updated successfully!')
                        except IntegrityError:
                            messages.warning(request, 
                                f'Student saved but user account already exists for ID: {member.member_id}')
                    else:
                        if action == 'Add':
                            messages.success(request, f'Student {member.get_full_name()} created successfully!')
                        else:
                            messages.success(request, 'Student updated successfully!')
                    
                    return redirect('eqrApp:member_list')
                    
            except IntegrityError as e:
                if 'member_id' in str(e):
                    messages.error(request, f'Student ID {form.cleaned_data.get("member_id")} already exists')
                elif 'email' in str(e):
                    messages.error(request, f'Email {form.cleaned_data.get("email")} is already in use')
                else:
                    messages.error(request, 'This student already exists in the system')
            except ValidationError as e:
                messages.error(request, str(e))
            except Exception as e:
                messages.error(request, f'Error saving student: {str(e)}')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')
    else:
        form = MemberForm(instance=member, teacher=request.user)
    
    return render(request, 'manage_member.html', {
        'form': form,
        'action': action,
        'page_title': f'{action} Student'
    })

@login_required
@require_http_methods(["POST"])
def delete_member(request, member_id):
    """Delete a student"""
    try:
        member = get_object_or_404(Member, member_id=member_id)
        
        # Check permission
        if member.section and member.section.teacher != request.user and not request.user.is_superuser:
            return JsonResponse({
                'success': False, 
                'error': 'You do not have permission to delete this student'
            }, status=403)
        
        student_name = member.get_full_name()
        member.delete()
        
        return JsonResponse({
            'success': True, 
            'message': f'Student {student_name} deleted successfully'
        })
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error deleting student: {str(e)}'
        }, status=500)

@login_required
@require_http_methods(["POST"])
def mass_delete_members(request):
    """Delete multiple students at once"""
    member_ids = request.POST.getlist('member_ids')
    if not member_ids:
        return JsonResponse({
            'success': False, 
            'message': 'No students selected'
        }, status=400)
    
    try:
        with transaction.atomic():
            members = Member.objects.filter(member_id__in=member_ids)
            
            # Check permissions
            for member in members:
                if member.section and member.section.teacher != request.user and not request.user.is_superuser:
                    return JsonResponse({
                        'success': False,
                        'message': f'You do not have permission to delete {member.get_full_name()}'
                    }, status=403)
            
            # Delete associated User accounts
            User.objects.filter(username__in=member_ids).delete()
            
            # Delete members
            count = members.delete()[0]
            
            return JsonResponse({
                'success': True,
                'message': f'Successfully deleted {count} student(s)'
            })
            
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'Error deleting students: {str(e)}'
        }, status=500)

# ============= BULK ATTENDANCE MANAGEMENT =============
@login_required
@teacher_required
def bulk_edit_attendance(request, session_id):
    """Bulk edit attendance for a class session"""
    try:
        session = get_object_or_404(ClassSession, pk=session_id)
        
        if session.teacher != request.user:
            messages.error(request, "You don't have permission to edit this session")
            return redirect('eqrApp:teacher_dashboard')
        
        members = Member.objects.filter(section=session.section).order_by('last_name', 'first_name')
        
        attendances = {}
        for attendance in Attendance.objects.filter(class_session=session).select_related('member'):
            attendances[attendance.member.member_id] = attendance.status
        
        for member in members:
            member.attendance_status = attendances.get(member.member_id, 'absent')
        
        return render(request, 'bulk_edit_attendance.html', {
            'session': session,
            'members': members,
            'page_title': f'Edit Attendance - {session.subject.name} ({session.section.name})'
        })
    except Exception as e:
        messages.error(request, f'Error loading attendance editor: {str(e)}')
        return redirect('eqrApp:teacher_dashboard')

@login_required
@teacher_required
@require_http_methods(["POST"])
def save_bulk_attendance(request, session_id):
    """Save bulk attendance edits"""
    try:
        session = get_object_or_404(ClassSession, pk=session_id)
        
        if session.teacher != request.user:
            return JsonResponse({
                'success': False, 
                'message': 'Not authorized'
            }, status=403)
        
        members = Member.objects.filter(section=session.section)
        count_updated = 0
        errors = []
        
        with transaction.atomic():
            for member in members:
                status_key = f'status_{member.member_id}'
                
                status = request.POST.get(status_key, 'absent')
                
                if status not in ['present', 'absent', 'late']:
                    errors.append(f"Invalid status for {member.get_full_name()}")
                    continue
                
                try:
                    attendance, created = Attendance.objects.get_or_create(
                        class_session=session,
                        member=member,
                        defaults={
                            'status': status,
                            'timestamp': timezone.now()
                        }
                    )
                    
                    if not created and attendance.status != status:
                        attendance.status = status
                        attendance.timestamp = timezone.now()
                        attendance.save(skip_auto_calculation=True)
                    elif created:
                        attendance.status = status
                        attendance.save(skip_auto_calculation=True)
                    
                    count_updated += 1
                except ValidationError as e:
                    errors.append(f"Error for {member.get_full_name()}: {str(e)}")
        
        if errors:
            messages.warning(request, f'Updated {count_updated} records with errors: {"; ".join(errors[:3])}')
        else:
            messages.success(request, f'Successfully updated attendance for {count_updated} students!')
        
    except Exception as e:
        messages.error(request, f'Error updating attendance: {str(e)}')
    
    return redirect('eqrApp:session_detail', pk=session_id)

# ============= QR CODE GENERATION =============
@login_required
def generate_session_qr(request, session_id):
    """Generate encrypted QR codes for all students in a class session"""
    try:
        session = get_object_or_404(ClassSession, pk=session_id)
        
        if not request.user.is_staff or session.teacher != request.user:
            return JsonResponse({
                'success': False, 
                'error': 'Not authorized'
            }, status=403)
        
        members = Member.objects.filter(section=session.section)
        
        if not members.exists():
            return JsonResponse({
                'success': False,
                'error': 'No students found in this section'
            }, status=400)
        
        counter = 0
        errors = []
        
        for member in members:
            try:
                qr_data = {
                    'session_id': session.id,
                    'member_id': member.member_id,
                    'subject': session.subject.name,
                    'section': session.section.name,
                    'date': session.date.strftime('%Y-%m-%d'),
                    'start_time': session.start_time.strftime('%H:%M') if session.start_time else None,
                    'end_time': session.end_time.strftime('%H:%M') if session.end_time else None,
                    'timestamp': timezone.now().isoformat(),
                }
                
                encrypted_data = encrypt_qr_data(qr_data)
                if not encrypted_data:
                    errors.append(f"Failed to encrypt data for {member.get_full_name()}")
                    continue
                
                qr_code, created = QRCode.objects.update_or_create(
                    member=member,
                    class_session=session,
                    defaults={'encrypted_data': encrypted_data}
                )
                
                counter += 1
            except Exception as e:
                errors.append(f"Error for {member.get_full_name()}: {str(e)}")
        
        if errors:
            return JsonResponse({
                'success': True,
                'message': f'Generated {counter} QR codes with some errors',
                'errors': errors[:5]
            })
        
        return JsonResponse({
            'success': True, 
            'message': f'Generated encrypted QR codes for {counter} students'
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error generating QR codes: {str(e)}'
        }, status=500)

@login_required
def get_member_session_qr(request, session_id):
    """Get QR code for a specific student and class session"""
    try:
        session = get_object_or_404(ClassSession, pk=session_id)
        
        if not request.user.is_staff:
            try:
                member = Member.objects.get(member_id=request.user.username)
            except Member.DoesNotExist:
                return JsonResponse({
                    'success': False, 
                    'error': 'Student account not found'
                }, status=404)
            
            if member.section != session.section:
                return JsonResponse({
                    'success': False, 
                    'error': 'You are not enrolled in this section'
                }, status=403)
        else:
            return JsonResponse({
                'success': False, 
                'error': 'Not available for teachers'
            }, status=403)
        
        try:
            qr_code = QRCode.objects.get(member=member, class_session=session)
        except QRCode.DoesNotExist:
            # Generate QR code on-the-fly
            try:
                qr_data = {
                    'member_id': member.member_id,
                    'session_id': session.id,
                    'subject': session.subject.name,
                    'section': session.section.name,
                    'date': session.date.strftime('%Y-%m-%d'),
                    'start_time': session.start_time.strftime('%H:%M') if session.start_time else None,
                    'end_time': session.end_time.strftime('%H:%M') if session.end_time else None,
                    'timestamp': timezone.now().isoformat(),
                }
                
                encrypted_data = encrypt_qr_data(qr_data)
                if not encrypted_data:
                    return JsonResponse({
                        'success': False, 
                        'error': 'Failed to generate QR code'
                    }, status=500)
                    
                qr_code = QRCode.objects.create(
                    member=member,
                    class_session=session,
                    encrypted_data=encrypted_data
                )
                    
            except Exception as e:
                return JsonResponse({
                    'success': False, 
                    'error': f'Error generating QR code: {str(e)}'
                }, status=500)
        
        qr_data_uri = qr_code.generate_qr_image_data_uri()
        
        if not qr_data_uri:
            return JsonResponse({
                'success': False, 
                'error': 'Failed to generate QR image'
            }, status=500)
            
        return JsonResponse({
            'success': True, 
            'qr_code': qr_data_uri,
            'member_id': member.member_id,
            'session_id': session.id,
            'subject': session.subject.name,
            'section': session.section.name,
            'date': session.date.strftime('%Y-%m-%d'),
            'time': f"{session.start_time.strftime('%H:%M')} - {session.end_time.strftime('%H:%M')}" if session.start_time and session.end_time else "All day",
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error processing request: {str(e)}'
        }, status=500)

# ============= SESSION MANAGEMENT =============
@login_required
@require_http_methods(["POST"])
def delete_session(request, pk):
    """Delete a class session"""
    try:
        session = get_object_or_404(ClassSession, pk=pk)
        
        if session.teacher != request.user and not request.user.is_superuser:
            return JsonResponse({
                'success': False, 
                'message': 'You do not have permission to delete this session'
            }, status=403)
        
        session_name = f"{session.subject.name} - {session.section.name}"
        session.delete()
        
        return JsonResponse({
            'success': True, 
            'message': f'Session "{session_name}" deleted successfully'
        })
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'message': f'Error deleting session: {str(e)}'
        }, status=500)

@login_required
def session_attendance_stats(request, session_id):
    """Get attendance statistics for a class session (AJAX)"""
    try:
        session = get_object_or_404(ClassSession, pk=session_id)
        total_students = Member.objects.filter(section=session.section).count()
        
        present_count = Attendance.objects.filter(class_session=session, status='present').count()
        late_count = Attendance.objects.filter(class_session=session, status='late').count()
        absent_count = total_students - (present_count + late_count)
        
        present_percentage = round((present_count / total_students) * 100) if total_students > 0 else 0
        late_percentage = round((late_count / total_students) * 100) if total_students > 0 else 0
        absent_percentage = round((absent_count / total_students) * 100) if total_students > 0 else 0
        
        return JsonResponse({
            'present': present_count,
            'late': late_count,
            'absent': absent_count,
            'present_percentage': present_percentage,
            'late_percentage': late_percentage,
            'absent_percentage': absent_percentage,
            'total_students': total_students
        })
    except Exception as e:
        return JsonResponse({
            'error': f'Error loading statistics: {str(e)}'
        }, status=500)

# ============= SUBJECT & SECTION MANAGEMENT =============
@login_required
@teacher_required
def manage_subjects(request):
    """Manage subjects taught by the teacher"""
    subjects = Subject.objects.filter(teacher=request.user).annotate(
        session_count=Count('sessions')
    ).order_by('name')
    
    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # Check for duplicates
                    if Subject.objects.filter(
                        name=form.cleaned_data['name'],
                        teacher=request.user
                    ).exists():
                        messages.error(request, f'You already have a subject named "{form.cleaned_data["name"]}"')
                        return render(request, 'manage_subjects.html', {
                            'subjects': subjects,
                            'form': form,
                            'page_title': 'Manage Subjects'
                        })
                    
                    subject = form.save(commit=False)
                    subject.teacher = request.user
                    subject.save()
                    messages.success(request, f'Subject "{subject.name}" added successfully!')
                    return redirect('eqrApp:manage_subjects')
            except IntegrityError:
                messages.error(request, 'This subject already exists in your account')
            except Exception as e:
                messages.error(request, f'Error adding subject: {str(e)}')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')
    else:
        form = SubjectForm()
    
    return render(request, 'manage_subjects.html', {
        'subjects': subjects,
        'form': form,
        'page_title': 'Manage Subjects'
    })

@login_required
@require_http_methods(["POST"])
def delete_subject(request, subject_id):
    """Delete a subject"""
    try:
        subject = get_object_or_404(Subject, pk=subject_id)
        
        if subject.teacher != request.user and not request.user.is_superuser:
            return JsonResponse({
                'success': False,
                'error': 'You do not have permission to delete this subject'
            }, status=403)
        
        # Check if subject has sessions
        session_count = subject.sessions.count()
        if session_count > 0:
            return JsonResponse({
                'success': False,
                'error': f'Cannot delete "{subject.name}" because it has {session_count} existing class session(s). Please delete those sessions first.'
            }, status=400)
        
        subject_name = subject.name
        subject.delete()
        
        return JsonResponse({
            'success': True,
            'message': f'Subject "{subject_name}" deleted successfully'
        })
        
    except Subject.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': 'Subject not found'
        }, status=404)
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': f'Error deleting subject: {str(e)}'
        }, status=500)

@login_required
@teacher_required
def manage_sections(request):
    """Manage sections taught by the teacher"""
    sections = Section.objects.filter(teacher=request.user).annotate(
        student_count=Count('members')
    ).order_by('name')
    
    if request.method == 'POST':
        form = SectionForm(request.POST, teacher=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # Check for duplicates
                    if Section.objects.filter(
                        name=form.cleaned_data['name'],
                        teacher=request.user
                    ).exists():
                        messages.error(request, f'You already have a section named "{form.cleaned_data["name"]}"')
                        return render(request, 'manage_sections.html', {
                            'sections': sections,
                            'form': form,
                            'page_title': 'Manage Sections'
                        })
                    
                    section = form.save(commit=False)
                    section.teacher = request.user
                    section.save()
                    form.save_m2m()
                    messages.success(request, f'Section "{section.name}" added successfully!')
                    return redirect('eqrApp:manage_sections')
            except IntegrityError:
                messages.error(request, 'This section already exists in your account')
            except Exception as e:
                messages.error(request, f'Error adding section: {str(e)}')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')
    else:
        form = SectionForm(teacher=request.user)
    
    return render(request, 'manage_sections.html', {
        'sections': sections,
        'form': form,
        'page_title': 'Manage Sections'
    })

@login_required
@require_http_methods(["POST"])
def delete_section(request, section_id):
    """Delete a section"""
    try:
        section = get_object_or_404(Section, pk=section_id)
        
        if section.teacher != request.user and not request.user.is_superuser:
            return JsonResponse({
                'success': False,
                'error': 'You do not have permission to delete this section'
            }, status=403)
        
        # Check if section has students
        student_count = section.members.count()
        if student_count > 0:
            return JsonResponse({
                'success': False,
                'error': f'Cannot delete "{section.name}" because it has {student_count} enrolled student(s). Please remove or transfer the students first.'
            }, status=400)
        
        section_name = section.name
        section.delete()
        
        return JsonResponse({
            'success': True,
            'message': f'Section "{section_name}" deleted successfully'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': f'Error deleting section: {str(e)}'
        }, status=500)

# ============= PARENT MANAGEMENT =============
@login_required
@teacher_required
def manage_parents(request):
    """Manage parent accounts and student associations"""
    try:
        parents = StudentParent.objects.all().prefetch_related(
            'student_relationships__student'
        )
        
        all_students = Member.objects.filter(
            section__teacher=request.user
        ).select_related('section').order_by('last_name', 'first_name')
        
        return render(request, 'manage_parents.html', {
            'parents': parents,
            'all_students': all_students,
            'page_title': 'Manage Parent Accounts'
        })
    except Exception as e:
        messages.error(request, f'Error loading parent management: {str(e)}')
        return redirect('eqrApp:teacher_dashboard')

@login_required
@require_http_methods(["POST"])
def create_parent_account(request):
    """Create a new parent account"""
    username = request.POST.get('username', '').strip()
    password = request.POST.get('password', '')
    email = request.POST.get('email', '').strip()
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    
    if not username or not password:
        return JsonResponse({
            'success': False, 
            'error': 'Username and password are required'
        }, status=400)
    
    if len(password) < 6:
        return JsonResponse({
            'success': False,
            'error': 'Password must be at least 6 characters long'
        }, status=400)
    
    try:
        with transaction.atomic():
            # Check if username exists
            if User.objects.filter(username=username).exists():
                return JsonResponse({
                    'success': False,
                    'error': f'Username "{username}" is already taken'
                }, status=400)
            
            # Check if email exists (if provided)
            if email and User.objects.filter(email=email).exists():
                return JsonResponse({
                    'success': False,
                    'error': f'Email "{email}" is already registered'
                }, status=400)
            
            user = User.objects.create_user(
                username=username,
                password=password,
                email=email,
                first_name=first_name,
                last_name=last_name
            )
            
            parent = StudentParent.objects.create(user=user)
            
            return JsonResponse({
                'success': True,
                'message': f'Parent account "{username}" created successfully!'
            })
    except IntegrityError as e:
        return JsonResponse({
            'success': False, 
            'error': 'Username or email already exists'
        }, status=400)
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error creating account: {str(e)}'
        }, status=500)

@login_required
@require_http_methods(["POST"])
def assign_student_to_parent(request):
    """Assign a student to a parent account"""
    parent_id = request.POST.get('parent_id')
    student_id = request.POST.get('student_id')
    
    if not parent_id or not student_id:
        return JsonResponse({
            'success': False,
            'error': 'Parent and student are required'
        }, status=400)
    
    try:
        parent = StudentParent.objects.get(pk=parent_id)
        student = Member.objects.get(member_id=student_id)
        
        # Check if relationship already exists
        if ParentStudentRelationship.objects.filter(parent=parent, student=student).exists():
            return JsonResponse({
                'success': False, 
                'error': f'{student.get_full_name()} is already assigned to this parent'
            }, status=400)
        
        ParentStudentRelationship.objects.create(
            parent=parent,
            student=student,
            relationship='guardian'
        )
        
        return JsonResponse({
            'success': True,
            'message': f'{student.get_full_name()} assigned to parent account successfully'
        })
    except StudentParent.DoesNotExist:
        return JsonResponse({
            'success': False, 
            'error': 'Parent account not found'
        }, status=404)
    except Member.DoesNotExist:
        return JsonResponse({
            'success': False, 
            'error': 'Student not found'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error assigning student: {str(e)}'
        }, status=500)
    
@login_required
@require_http_methods(["POST"])
def remove_student_from_parent(request):
    """Remove a student from a parent account"""
    parent_id = request.POST.get('parent_id')
    student_id = request.POST.get('student_id')
    
    try:
        parent = StudentParent.objects.get(pk=parent_id)
        student = Member.objects.get(member_id=student_id)
        
        relationship = ParentStudentRelationship.objects.filter(
            parent=parent,
            student=student
        )
        
        if relationship.exists():
            relationship.delete()
            return JsonResponse({
                'success': True,
                'message': f'{student.get_full_name()} removed from parent account'
            })
        else:
            return JsonResponse({
                'success': False,
                'error': 'This student is not assigned to this parent'
            }, status=400)
            
    except StudentParent.DoesNotExist:
        return JsonResponse({
            'success': False, 
            'error': 'Parent account not found'
        }, status=404)
    except Member.DoesNotExist:
        return JsonResponse({
            'success': False, 
            'error': 'Student not found'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error removing student: {str(e)}'
        }, status=500)

@login_required
@require_http_methods(["POST"])
def delete_parent(request, parent_id):
    """Delete a parent account"""
    try:
        parent = StudentParent.objects.get(pk=parent_id)
        user = parent.user
        username = user.username
        
        parent.delete()
        user.delete()
        
        return JsonResponse({
            'success': True, 
            'message': f'Parent account "{username}" deleted successfully'
        })
    except StudentParent.DoesNotExist:
        return JsonResponse({
            'success': False, 
            'error': 'Parent account not found'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': f'Error deleting parent: {str(e)}'
        }, status=500)

# ============= UTILITY VIEWS =============
@require_http_methods(["GET"])
def get_member(request, member_id):
    """Get member details (AJAX)"""
    try:
        member = get_object_or_404(Member, member_id=member_id)
        return JsonResponse({
            'member_id': member.member_id,
            'first_name': member.first_name,
            'last_name': member.last_name,
            'email': member.email,
            'section': member.section.name if member.section else None,
            'section_id': member.section.id if member.section else None
        })
    except Exception as e:
        return JsonResponse({
            'error': f'Error loading member: {str(e)}'
        }, status=500)

@require_http_methods(["POST"])
def update_member(request, member_id):
    """Update member via AJAX"""
    try:
        member = get_object_or_404(Member, member_id=member_id)
        form = MemberForm(request.POST, instance=member, teacher=request.user)
        
        if form.is_valid():
            member = form.save()
            return JsonResponse({'success': True})
        else:
            return JsonResponse({
                'success': False, 
                'error': form.errors.as_json()
            })
    except Exception as e:
        return JsonResponse({
            'success': False, 
            'error': str(e)
        }, status=500)

# Legacy compatibility
@login_required
def home(request):
    """Redirect to appropriate dashboard based on user role"""
    if request.user.is_staff:
        return redirect('eqrApp:teacher_dashboard')
    elif StudentParent.objects.filter(user=request.user).exists():
        return redirect('eqrApp:parent_dashboard')
    else:
        return redirect('eqrApp:student_dashboard')

def attendee_dashboard(request):
    return redirect('eqrApp:student_dashboard')

def event_detail(request, pk):
    return redirect('eqrApp:session_detail', pk=pk)

def event_list(request):
    return redirect('eqrApp:session_list')

def create_event(request):
    return redirect('eqrApp:create_class_session')

@login_required
@require_http_methods(["POST"])
def delete_event(request, pk):
    return delete_session(request, pk)

def generate_event_qr(request, event_id):
    return generate_session_qr(request, event_id)

def get_member_event_qr(request, event_id):
    return get_member_session_qr(request, event_id)

def event_attendance_stats(request, event_id):
    return session_attendance_stats(request, event_id)
    