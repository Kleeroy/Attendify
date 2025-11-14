from django import forms
from django.contrib.auth.models import User
from .models import Member, ClassSession, Subject, Section, StudentParent, ParentStudentRelationship
from django.core.exceptions import ValidationError


# --- 1. Authentication Form ---

class LoginForm(forms.Form):
    """Form for teacher, student, and parent login"""
    username = forms.CharField(
        max_length=150,
        label="Username",
        widget=forms.TextInput(attrs={
            'placeholder': 'Student Number or Username',
            'class': 'form-control',
            'autocomplete': 'username'
        })
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Password',
            'class': 'form-control',
            'autocomplete': 'current-password'
        })
    )


# --- 2. Subject Management Form ---

class SubjectForm(forms.ModelForm):
    """Form for creating or editing a Subject"""
    class Meta:
        model = Subject
        fields = ['name', 'code', 'description']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Mathematics'
            }),
            'code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., MATH101 (optional)'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional subject description'
            })
        }
        labels = {
            'name': 'Subject Name *',
            'code': 'Subject Code',
            'description': 'Description'
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Note: 'teacher' field is set automatically in views


# --- 3. Section Management Form ---

class SectionForm(forms.ModelForm):
    """Form for creating or editing a Section"""
    class Meta:
        model = Section
        fields = ['name', 'year_level', 'subjects']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Grade 7-A'
            }),
            'year_level': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Grade 7'
            }),
            'subjects': forms.CheckboxSelectMultiple()
        }
        labels = {
            'name': 'Section Name *',
            'year_level': 'Year Level',
            'subjects': 'Subjects Taught'
        }

    def __init__(self, *args, **kwargs):
        teacher = kwargs.pop('teacher', None)
        super().__init__(*args, **kwargs)
        
        # Filter subjects to only show those created by this teacher
        if teacher:
            self.fields['subjects'].queryset = Subject.objects.filter(teacher=teacher)
        
        # Make subjects optional
        self.fields['subjects'].required = False
        self.fields['subjects'].help_text = "Select subjects taught to this section"


# --- 4. Class Session Form ---

class ClassSessionForm(forms.ModelForm):
    """Form for creating a new Class Session"""
    
    class Meta:
        model = ClassSession
        fields = ['subject', 'section', 'date', 'start_time', 'end_time', 'description']
        widgets = {
            'date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control'
            }),
            'start_time': forms.TimeInput(attrs={
                'type': 'time',
                'class': 'form-control'
            }),
            'end_time': forms.TimeInput(attrs={
                'type': 'time',
                'class': 'form-control'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional session description or notes'
            })
        }
        labels = {
            'subject': 'Subject *',
            'section': 'Section *',
            'date': 'Date *',
            'start_time': 'Start Time',
            'end_time': 'End Time',
            'description': 'Description/Notes'
        }

    def __init__(self, *args, **kwargs):
        # Accept teacher parameter to filter querysets
        teacher = kwargs.pop('teacher', None)
        super().__init__(*args, **kwargs)
        
        # Filter subjects and sections to only show those managed by the teacher
        if teacher:
            self.fields['subject'].queryset = Subject.objects.filter(teacher=teacher)
            self.fields['section'].queryset = Section.objects.filter(teacher=teacher)
        
        # Update widget attributes
        self.fields['subject'].widget.attrs.update({'class': 'form-control'})
        self.fields['section'].widget.attrs.update({'class': 'form-control'})
        
        # Add help text
        self.fields['subject'].help_text = "Select the subject for this session"
        self.fields['section'].help_text = "Select the section that will attend"
        self.fields['start_time'].help_text = "Session start time (optional)"
        self.fields['end_time'].help_text = "Session end time (optional)"

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get('start_time')
        end_time = cleaned_data.get('end_time')
        
        # Validate that end time is after start time
        if start_time and end_time and end_time <= start_time:
            raise ValidationError("End time must be after start time")
        
        return cleaned_data


# --- 5. Student (Member) Management Form ---

class MemberForm(forms.ModelForm):
    """
    Form for creating or editing a Student (Member) account.
    Handles student profile and account creation.
    """
    
    # Additional fields for account creation
    create_account = forms.BooleanField(
        required=False,
        initial=True,
        label="Create Login Account",
        help_text="Create a login account for this student",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    
    custom_password = forms.CharField(
        required=False,
        label="Custom Password (Optional)",
        help_text="Leave blank to use default password (student's last name)",
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Leave blank for default'
        })
    )

    class Meta:
        model = Member
        fields = [
            'member_id', 'first_name', 'last_name', 'email',
            'section', 'date_of_birth', 'contact_number', 'address', 'avatar'
        ]
        widgets = {
            'member_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 2024-001234'
            }),
            'first_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'First Name'
            }),
            'last_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Last Name'
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'student@example.com (optional)'
            }),
            'date_of_birth': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control'
            }),
            'contact_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '+63 XXX XXX XXXX'
            }),
            'address': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Complete Address'
            }),
            'avatar': forms.FileInput(attrs={
                'class': 'form-control'
            })
        }
        labels = {
            'member_id': 'Student Number *',
            'first_name': 'First Name *',
            'last_name': 'Last Name *',
            'email': 'Email Address',
            'section': 'Assigned Section *',
            'date_of_birth': 'Date of Birth',
            'contact_number': 'Contact Number',
            'address': 'Address',
            'avatar': 'Profile Picture'
        }

    def __init__(self, *args, **kwargs):
        # Accept teacher parameter to filter sections
        teacher = kwargs.pop('teacher', None)
        super().__init__(*args, **kwargs)
        
        # Filter sections to only show those managed by the teacher
        if teacher:
            self.fields['section'].queryset = Section.objects.filter(teacher=teacher)
        
        # Update widget attributes
        self.fields['section'].widget.attrs.update({'class': 'form-control'})
        
        # If editing existing member, disable create_account checkbox
        if self.instance and self.instance.pk and self.instance.user:
            self.fields['create_account'].widget.attrs['disabled'] = True
            self.fields['create_account'].initial = False
            self.fields['create_account'].help_text = "Account already exists"

    def clean_member_id(self):
        """Ensure member_id is unique"""
        member_id = self.cleaned_data.get('member_id')
        
        # Check if this is an update
        if self.instance and self.instance.pk:
            # Exclude current instance from uniqueness check
            if Member.objects.exclude(pk=self.instance.pk).filter(member_id=member_id).exists():
                raise forms.ValidationError("A student with this number already exists.")
        else:
            # New instance
            if Member.objects.filter(member_id=member_id).exists():
                raise forms.ValidationError("A student with this number already exists.")
        
        return member_id

    def clean_email(self):
        """Handle optional email and check uniqueness"""
        email = self.cleaned_data.get('email')
        
        # Allow empty email
        if not email:
            return None
        
        # Check uniqueness
        if self.instance and self.instance.pk:
            if Member.objects.exclude(pk=self.instance.pk).filter(email=email).exists():
                raise forms.ValidationError("A student with this email already exists.")
        else:
            if Member.objects.filter(email=email).exists():
                raise forms.ValidationError("A student with this email already exists.")
        
        return email

    def save(self, commit=True):
        """Custom save method to handle User account creation"""
        member = super().save(commit=False)
        
        # Handle account creation
        create_account = self.cleaned_data.get('create_account', False)
        custom_password = self.cleaned_data.get('custom_password', '')
        
        if commit:
            member.save()
            
            # Create user account if requested and doesn't exist
            if create_account and not member.user:
                if custom_password:
                    # Use custom password
                    user = User.objects.create_user(
                        username=member.member_id,
                        password=custom_password,
                        email=member.email or '',
                        first_name=member.first_name,
                        last_name=member.last_name
                    )
                    member.temp_password = "Custom password set"
                else:
                    # Use default password (handled by model method)
                    password = member.set_default_password()
                    user = User.objects.create_user(
                        username=member.member_id,
                        password=password,
                        email=member.email or '',
                        first_name=member.first_name,
                        last_name=member.last_name
                    )
                
                user.is_staff = False
                user.is_active = True
                user.save()
                
                member.user = user
                member.save(update_fields=['user', 'temp_password', 'password_generated_at'])
        
        return member


# --- 6. Parent Account Creation Form ---

class ParentAccountForm(forms.ModelForm):
    """Form for creating parent user accounts"""
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Username for login'
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Password'
        })
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Confirm Password'
        })
    )
    
    first_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'First Name'
        })
    )
    last_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Last Name'
        })
    )
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'parent@example.com (optional)'
        })
    )
    
    class Meta:
        model = StudentParent
        fields = ['contact_number', 'address']
        widgets = {
            'contact_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '+63 XXX XXX XXXX'
            }),
            'address': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Complete Address'
            })
        }

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if User.objects.filter(username=username).exists():
            raise ValidationError("This username is already taken.")
        return username

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')
        
        if password and confirm_password and password != confirm_password:
            raise ValidationError("Passwords do not match.")
        
        return cleaned_data

    def save(self, commit=True):
        # Create User account
        user = User.objects.create_user(
            username=self.cleaned_data['username'],
            password=self.cleaned_data['password'],
            email=self.cleaned_data.get('email', ''),
            first_name=self.cleaned_data['first_name'],
            last_name=self.cleaned_data['last_name']
        )
        user.is_staff = False
        user.is_active = True
        user.save()
        
        # Create StudentParent profile
        parent = super().save(commit=False)
        parent.user = user
        
        if commit:
            parent.save()
        
        return parent


# --- 7. Assign Student to Parent Form ---

class AssignStudentToParentForm(forms.Form):
    """Form to link a student to a parent account"""
    parent = forms.ModelChoiceField(
        queryset=StudentParent.objects.all(),
        widget=forms.Select(attrs={'class': 'form-control'}),
        label="Parent Account"
    )
    student = forms.ModelChoiceField(
        queryset=Member.objects.all(),
        widget=forms.Select(attrs={'class': 'form-control'}),
        label="Student"
    )
    relationship = forms.ChoiceField(
        choices=[
            ('mother', 'Mother'),
            ('father', 'Father'),
            ('guardian', 'Guardian'),
            ('other', 'Other')
        ],
        widget=forms.Select(attrs={'class': 'form-control'}),
        initial='guardian'
    )

    def __init__(self, *args, **kwargs):
        teacher = kwargs.pop('teacher', None)
        super().__init__(*args, **kwargs)
        
        # Filter students to only show those in teacher's sections
        if teacher:
            self.fields['student'].queryset = Member.objects.filter(
                section__teacher=teacher
            )


# --- 8. Attendance Form (for manual entry) ---

class AttendanceForm(forms.Form):
    """Form for manually recording attendance"""
    status = forms.ChoiceField(
        choices=[
            ('present', 'Present'),
            ('absent', 'Absent'),
            ('late', 'Late')
        ],
        widget=forms.RadioSelect(),
        initial='present'
    )
    remarks = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2,
            'placeholder': 'Optional remarks'
        })
    )