from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
import uuid
import qrcode
from io import BytesIO
from django.core.files import File
from PIL import Image
import base64


# ----------------------------
# SUBJECT MODEL
# ----------------------------

class Subject(models.Model):
    """Represents an academic subject"""
    name = models.CharField(max_length=150, help_text="e.g., Mathematics, Science")
    code = models.CharField(max_length=50, blank=True, null=True, help_text="e.g., MATH101, SCI202")
    description = models.TextField(blank=True, null=True)
    teacher = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name="subjects",
        help_text="Teacher assigned to this subject"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        unique_together = ('name', 'teacher')

    def __str__(self):
        return f"{self.name}" + (f" ({self.code})" if self.code else "")
    
    def can_delete(self):
        """Check if subject can be safely deleted"""
        return not self.sessions.exists()
    
    def delete(self, *args, **kwargs):
        """Prevent deletion if subject has sessions"""
        session_count = self.sessions.count()
        if session_count > 0:
            raise ValidationError(
                f"Cannot delete subject '{self.name}' because it has {session_count} existing class session(s). "
                f"Please delete those sessions first."
            )
        super().delete(*args, **kwargs)


class Section(models.Model):
    """Represents a class section (e.g., Grade 7-A, Grade 8-B)"""
    name = models.CharField(max_length=100, help_text="e.g., Grade 7-A")
    year_level = models.CharField(max_length=50, blank=True, null=True, help_text="e.g., Grade 7, Grade 8")
    teacher = models.ForeignKey(
        User, 
        on_delete=models.CASCADE,
        related_name="managed_sections",
        help_text="Teacher who manages this section"
    )
    subjects = models.ManyToManyField(
        Subject,
        related_name="sections",
        blank=True,
        help_text="Subjects taught to this section"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        unique_together = ('name', 'teacher')

    def __str__(self):
        return self.name

    def get_student_count(self):
        return self.members.count()
    
    def delete(self, *args, **kwargs):
        """Prevent deletion if section has students"""
        student_count = self.members.count()
        if student_count > 0:
            raise ValidationError(
                f"Cannot delete section '{self.name}' because it has {student_count} enrolled student(s). "
                f"Please remove or transfer the students first."
            )
        super().delete(*args, **kwargs)


class StudentParent(models.Model):
    """Represents a parent/guardian account with login access"""
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='parent_profile',
        help_text="User account for parent login"
    )
    contact_number = models.CharField(max_length=20, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['user__last_name', 'user__first_name']
        verbose_name = "Parent"
        verbose_name_plural = "Parents"

    def __str__(self):
        return f"{self.user.get_full_name()} (Parent)"

    def get_full_name(self):
        return self.user.get_full_name() or self.user.username


class Member(models.Model):
    """Represents a student member"""
    member_id = models.CharField(
        max_length=100, 
        unique=True,
        primary_key=True,
        help_text="Unique student identification number (used as username)"
    )
    first_name = models.CharField(max_length=250)
    last_name = models.CharField(max_length=250)
    email = models.EmailField(unique=True, null=True, blank=True)
    
    section = models.ForeignKey(
        Section, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='members',
        help_text="Student's assigned section"
    )
    
    avatar = models.ImageField(upload_to='member_avatars/', blank=True, null=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True, null=True)
    contact_number = models.CharField(max_length=20, blank=True, null=True)
    
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='student_profile',
        help_text="Linked user account for login"
    )
    temp_password = models.CharField(max_length=50, blank=True, null=True)
    password_generated_at = models.DateTimeField(null=True, blank=True)
    
    date_created = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['last_name', 'first_name']
        verbose_name = "Student"
        verbose_name_plural = "Students"

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.member_id})"

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def set_default_password(self):
        """Generate default password (last name or default)"""
        password = self.last_name.strip().lower() if self.last_name else "student123"
        self.temp_password = password
        self.password_generated_at = timezone.now()
        return password

    def create_user_account(self):
        """Create or update Django User account for student login"""
        if not self.user:
            # Check if username already exists
            if User.objects.filter(username=self.member_id).exists():
                raise ValidationError(
                    f"A user account with username '{self.member_id}' already exists."
                )
            
            password = self.set_default_password()
            
            try:
                user = User.objects.create_user(
                    username=self.member_id,
                    password=password,
                    email=self.email or '',
                    first_name=self.first_name,
                    last_name=self.last_name
                )
                user.is_staff = False
                user.is_active = True
                user.save()
                
                self.user = user
                self.save(update_fields=['user', 'temp_password', 'password_generated_at'])
                return password
            except Exception as e:
                raise ValidationError(f"Error creating user account: {str(e)}")
        return None

    def get_attendance_rate(self):
        """Calculate overall attendance rate"""
        if not self.section:
            return 0
        
        total_sessions = Attendance.objects.filter(
            member=self,
            class_session__section=self.section
        ).count()
        
        if total_sessions == 0:
            return 0
        
        attended = Attendance.objects.filter(
            member=self, 
            status__in=['present', 'late']
        ).count()
        
        return round((attended / total_sessions) * 100, 1)

    def clean(self):
        """Validation before saving"""
        # Validate member_id format
        if self.member_id and not self.member_id.strip():
            raise ValidationError({'member_id': 'Student ID cannot be empty'})
        
        # Validate names
        if not self.first_name or not self.first_name.strip():
            raise ValidationError({'first_name': 'First name is required'})
        
        if not self.last_name or not self.last_name.strip():
            raise ValidationError({'last_name': 'Last name is required'})
        
        # Handle empty email
        if self.email == "":
            self.email = None

    def save(self, *args, **kwargs):
        # Handle empty email
        if self.email == "":
            self.email = None
        
        # Run validation
        self.full_clean()
        
        super().save(*args, **kwargs)


class ParentStudentRelationship(models.Model):
    """Links parents to their children"""
    parent = models.ForeignKey(
        StudentParent,
        on_delete=models.CASCADE,
        related_name='student_relationships'
    )
    student = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='parent_relationships'
    )
    relationship = models.CharField(
        max_length=50,
        choices=[
            ('mother', 'Mother'),
            ('father', 'Father'),
            ('guardian', 'Guardian'),
            ('other', 'Other')
        ],
        default='guardian'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('parent', 'student')
        verbose_name = "Parent-Student Link"
        verbose_name_plural = "Parent-Student Links"

    def __str__(self):
        return f"{self.parent.get_full_name()} → {self.student.get_full_name()}"


# Add convenience property to StudentParent model
@property
def children(self):
    """Get all students linked to this parent"""
    return Member.objects.filter(
        parent_relationships__parent=self
    ).distinct()

StudentParent.children = children


class ClassSession(models.Model):
    """Represents a single class session"""
    subject = models.ForeignKey(
        Subject, 
        on_delete=models.CASCADE,
        related_name='sessions',
        help_text="Subject for this session"
    )
    section = models.ForeignKey(
        Section, 
        on_delete=models.CASCADE,
        related_name='sessions',
        help_text="Section attending this session"
    )
    teacher = models.ForeignKey(
        User, 
        on_delete=models.CASCADE,
        related_name='class_sessions',
        help_text="Teacher conducting the session"
    )
    
    date = models.DateField(
        default=timezone.now,
        help_text="Date of the session"
    )
    start_time = models.TimeField(
        null=True,
        blank=True,
        help_text="Start time of the session"
    )
    end_time = models.TimeField(
        null=True,
        blank=True,
        help_text="End time of the session"
    )
    
    description = models.TextField(blank=True, null=True, help_text="Optional session notes")
    
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_sessions'
    )

    class Meta:
        ordering = ['-date', '-start_time']
        verbose_name = "Class Session"
        verbose_name_plural = "Class Sessions"

    def __str__(self):
        date_str = self.date.strftime('%b %d, %Y')
        time_str = f" at {self.start_time.strftime('%I:%M %p')}" if self.start_time else ""
        return f"{self.subject.name} - {self.section.name} ({date_str}{time_str})"

    @property
    def name(self):
        """Compatibility property for templates expecting 'name' field"""
        return f"{self.subject.name} - {self.section.name}"

    def get_formatted_datetime(self):
        date_str = self.date.strftime('%B %d, %Y')
        if self.start_time:
            return f"{date_str} at {self.start_time.strftime('%I:%M %p')}"
        return date_str

    def get_attendance_count(self):
        """Get number of students who attended"""
        return self.attendance_set.filter(status__in=['present', 'late']).count()

    def get_total_students(self):
        """Get total students in the section"""
        return self.section.members.count()

    def get_attendance_rate(self):
        """Calculate attendance rate for this session"""
        total = self.get_total_students()
        if total == 0:
            return 0
        attended = self.get_attendance_count()
        return round((attended / total) * 100, 1)

    def clean(self):
        """Validation before saving"""
        # Validate end time is after start time
        if self.start_time and self.end_time:
            if self.end_time <= self.start_time:
                raise ValidationError({
                    'end_time': 'End time must be after start time'
                })


class Attendance(models.Model):
    """Records student attendance for a class session"""
    
    STATUS_CHOICES = [
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('late', 'Late'),
    ]
    
    class_session = models.ForeignKey(
        ClassSession, 
        on_delete=models.CASCADE,
        related_name='attendance_set',
        help_text="Class session this attendance is for"
    )
    member = models.ForeignKey(
        Member, 
        on_delete=models.CASCADE,
        related_name='attendance',
        help_text="Student who attended"
    )
    timestamp = models.DateTimeField(
        default=timezone.now,
        help_text="When the student scanned/recorded attendance"
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='present'
    )
    
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        unique_together = ('class_session', 'member')
        ordering = ['-timestamp']
        verbose_name = "Attendance Record"
        verbose_name_plural = "Attendance Records"

    def __str__(self):
        return f"{self.member.get_full_name()} - {self.class_session.subject.name} ({self.status})"

    def get_status_display(self):
        """Get human-readable status"""
        return dict(self.STATUS_CHOICES).get(self.status, self.status)

    def get_formatted_time(self):
        return self.timestamp.strftime('%I:%M %p')

    def clean(self):
        """Validation: Ensure student belongs to the session's section"""
        if self.member.section != self.class_session.section:
            raise ValidationError(
                f"Student {self.member.get_full_name()} is not enrolled in {self.class_session.section.name}. "
                f"They are in {self.member.section.name if self.member.section else 'no section'}."
            )

    def save(self, *args, **kwargs):
        # Skip auto-calculation if explicitly requested (for bulk edits)
        skip_auto_calculation = kwargs.pop('skip_auto_calculation', False)
        
        if not skip_auto_calculation:
            # Auto-calculate status based on arrival time vs session start time
            if self.class_session.start_time and not self.pk:  # Only for new records
                from django.utils.timezone import make_aware
                from datetime import datetime
                
                try:
                    session_start = make_aware(
                        datetime.combine(self.class_session.date, self.class_session.start_time)
                    )
                    
                    time_difference = (self.timestamp - session_start).total_seconds() / 60
                    
                    if time_difference <= 10:  # Within 10 minutes
                        self.status = 'present'
                    else:
                        self.status = 'late'
                except Exception:
                    # If calculation fails, default to present
                    self.status = 'present'
        
        # Run validation
        try:
            self.clean()
        except ValidationError as e:
            # Re-raise with more context
            raise ValidationError(f"Cannot save attendance: {str(e)}")
        
        super().save(*args, **kwargs)


class QRCode(models.Model):
    """Store generated QR codes for class sessions and members"""
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='qr_codes'
    )
    class_session = models.ForeignKey(
        ClassSession,
        on_delete=models.CASCADE,
        related_name='qr_codes',
        null=True,
        blank=True
    )
    encrypted_data = models.TextField()
    qr_image = models.ImageField(upload_to='qr_codes/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('member', 'class_session')
        verbose_name = "QR Code"
        verbose_name_plural = "QR Codes"

    def __str__(self):
        if self.class_session:
            return f"QR Code for {self.member.get_full_name()} - {self.class_session.subject.name}"
        return f"QR Code for {self.member.get_full_name()}"

    def generate_qr_image(self):
        """Generate QR code image and save to field"""
        try:
            if not self.encrypted_data:
                return False
            
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=4,
            )
            qr.add_data(self.encrypted_data)
            qr.make(fit=True)
            
            img = qr.make_image(fill_color="black", back_color="white")
            
            buffer = BytesIO()
            img.save(buffer, format='PNG')
            filename = f'qr_{self.member.member_id}_{self.class_session.id if self.class_session else "general"}_{uuid.uuid4().hex[:8]}.png'
            self.qr_image.save(filename, File(buffer), save=False)
            
            return True
        except Exception as e:
            print(f"Error generating QR image: {e}")
            return False

    def generate_qr_image_data_uri(self):
        """Generate QR code as data URI for inline display"""
        try:
            if not self.encrypted_data:
                return None
            
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=4,
            )
            qr.add_data(self.encrypted_data)
            qr.make(fit=True)
            
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = BytesIO()
            img.save(buffer, format='PNG')
            img_str = base64.b64encode(buffer.getvalue()).decode()
            return f"data:image/png;base64,{img_str}"
        except Exception as e:
            print(f"Error generating QR data URI: {e}")
            return None


# Compatibility alias for old code
Event = ClassSession