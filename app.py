from flask import Flask, render_template, redirect, url_for, session, request, jsonify
import firebase_admin
from firebase_admin import credentials, firestore, auth, storage
import os
import json
from functools import wraps
from datetime import datetime
import time
from utils.matching import calculate_compatibility
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get the directory where app.py is located
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Initialize Flask with absolute paths for templates and static files
app = Flask(__name__, 
            template_folder=os.path.join(BASE_DIR, 'templates'),
            static_folder=os.path.join(BASE_DIR, 'static'),
            static_url_path='/static')
app.secret_key = os.environ.get('SECRET_KEY', 'dev_key_fixed_12345')

# Constants
USER_TYPE_STUDENT = 'student'
USER_TYPE_TUTOR = 'tutor'
USER_TYPE_ADMIN = 'admin'
ADMIN_EMAIL = 'chatterboxcreww@gmail.com'

# Disable caching for development
if os.environ.get('FLASK_DEBUG') == 'True':
    app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

# Initialize Firebase Admin SDK
# Support both environment variable (for Vercel) and file-based credentials (for local dev)
firebase_creds_json = os.environ.get('FIREBASE_CREDENTIALS')
if firebase_creds_json:
    # Parse JSON string from environment variable
    cred_dict = json.loads(firebase_creds_json)
    cred = credentials.Certificate(cred_dict)
else:
    # Fall back to local file (use absolute path)
    cred = credentials.Certificate(os.path.join(BASE_DIR, 'serviceAccountKey.json'))

firebase_admin.initialize_app(cred, {
    'storageBucket': os.environ.get('FIREBASE_STORAGE_BUCKET', 'tutor-f2942.firebasestorage.app')
})

# Initialize Firestore
db = firestore.client()
bucket = storage.bucket()


def login_required(f):
    """Decorator to require login for routes"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Decorator to require admin login for page routes"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('is_admin'):
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

def api_login_required(f):
    """Decorator to require login for API routes - returns JSON"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Authentication required'}), 401
        return f(*args, **kwargs)
    return decorated_function

def api_admin_required(f):
    """Decorator to require admin login for API routes - returns JSON"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('is_admin'):
            return jsonify({'error': 'Admin access required'}), 403
        return f(*args, **kwargs)
    return decorated_function


@app.route('/')
def home():
    """Home page with Student and Tutor buttons"""
    return render_template('home.html')

@app.route('/login/<user_type>')
def login(user_type):
    """Login page for student or tutor"""
    if user_type not in [USER_TYPE_STUDENT, USER_TYPE_TUTOR]:
        return redirect(url_for('home'))
    return render_template('login.html', user_type=user_type)

@app.route('/auth/google', methods=['POST'])
def google_auth():
    """Handle Google authentication"""
    try:
        data = request.get_json()
        id_token = data.get('idToken')
        user_type = data.get('userType')
        
        if not id_token or user_type not in [USER_TYPE_STUDENT, USER_TYPE_TUTOR]:
            return jsonify({'error': 'Invalid request'}), 400
        
        # Verify the ID token with clock skew tolerance and retry mechanism
        decoded_token = None
        max_retries = 2
        
        for attempt in range(max_retries):
            try:
                decoded_token = auth.verify_id_token(id_token, check_revoked=False)
                break  # Success, exit retry loop
            except auth.InvalidIdTokenError as token_error:
                error_msg = str(token_error)
                
                if 'Token used too early' in error_msg or 'clock' in error_msg.lower():
                    if attempt < max_retries - 1:
                        # Wait 3 seconds and retry (allows time to pass for token to become valid)
                        print(f"Clock skew detected, waiting 3 seconds before retry {attempt + 1}/{max_retries - 1}...")
                        time.sleep(3)
                        continue
                    else:
                        # Final attempt failed - provide helpful message
                        print(f"Clock skew error persists: {error_msg}")
                        return jsonify({
                            'error': 'Clock synchronization issue detected. Please run fix_clock.bat as Administrator to sync your system clock, then try again.'
                        }), 401
                else:
                    # Other token error
                    return jsonify({'error': f'Invalid token: {error_msg}'}), 401
        
        if not decoded_token:
            return jsonify({'error': 'Failed to verify token'}), 401
        
        uid = decoded_token['uid']
        email = decoded_token.get('email')
        name = decoded_token.get('name')
        picture = decoded_token.get('picture')
        
        # Check for Admin Access
        if email == ADMIN_EMAIL:
            session['user_id'] = uid
            session['user_email'] = email
            session['user_name'] = name
            session['user_type'] = USER_TYPE_ADMIN
            session['is_admin'] = True
            
            print(f"Admin login: {email}")
            return jsonify({
                'success': True,
                'redirect': url_for('admin_dashboard')
            })

        # Normal User Login
        collection_name = f"{user_type}s"  # 'students' or 'tutors'
        user_ref = db.collection(collection_name).document(uid)
        user_doc = user_ref.get()
        
        # Create or update user document
        user_data = {
            'uid': uid,
            'email': email,
            'name': name,
            'picture': picture,
            'user_type': user_type,
            'last_login': firestore.SERVER_TIMESTAMP
        }
        
        if not user_doc.exists:
            # New user - add created_at timestamp
            user_data['created_at'] = firestore.SERVER_TIMESTAMP
            user_ref.set(user_data)
            print(f"Created new {user_type} account for: {email}")
        else:
            # Existing user - update last login
            user_ref.update({
                'last_login': firestore.SERVER_TIMESTAMP,
                'picture': picture,
                'name': name
            })
            print(f"Updated {user_type} login for: {email}")
        
        # Set session
        session['user_id'] = uid
        session['user_type'] = user_type
        session['user_name'] = name
        session['user_email'] = email
        session.pop('is_admin', None) # Ensure not admin
        
        return jsonify({
            'success': True,
            'redirect': url_for('dashboard')
        })
        
    except Exception as e:
        print(f"Authentication error: {str(e)}")
        error_message = str(e)
        if 'clock' in error_message.lower():
            error_message = 'Please check your system clock settings and try again.'
        return jsonify({'error': error_message}), 401

@app.route('/dashboard')
@login_required
def dashboard():
    """Dashboard page after successful login"""
    user_id = session.get('user_id')
    user_type = session.get('user_type')
    user_name = session.get('user_name')
    user_email = session.get('user_email')
    
    # Redirect admin to admin dashboard
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard'))
    
    # Check if profile is completed
    collection_name = f"{user_type}s"
    user_ref = db.collection(collection_name).document(user_id)
    user_doc = user_ref.get()
    
    profile_completed = False
    profile_status = 'incomplete'
    incoming_requests = []
    sent_requests = []
    active_connections = []
    
    if user_doc.exists:
        user_data = user_doc.to_dict()
        profile_completed = user_data.get('profile_completed', False)
        profile_status = user_data.get('profile_status', 'incomplete')
        
        if user_type == USER_TYPE_STUDENT:
            # Get all matches for student
            matches_ref = db.collection('matches').where('student_id', '==', user_id).stream()
            for doc in matches_ref:
                match_data = doc.to_dict()
                match_data['id'] = doc.id
                
                # Fetch tutor details
                tutor_doc = db.collection('tutors').document(match_data['tutor_id']).get()
                if tutor_doc.exists:
                    tutor_data = tutor_doc.to_dict()
                    match_data['other_name'] = tutor_data.get('fullName') or tutor_data.get('name', 'Unknown')
                    match_data['other_subjects'] = tutor_data.get('subjects', [])
                    match_data['other_id'] = match_data['tutor_id']
                
                # Categorize by status
                if match_data.get('status') == 'pending_student':
                    # Tutor requested student - incoming for student
                    incoming_requests.append(match_data)
                elif match_data.get('status') == 'pending_tutor':
                    # Student requested tutor - sent by student
                    sent_requests.append(match_data)
                elif match_data.get('status') == 'active':
                    active_connections.append(match_data)
                    
        elif user_type == USER_TYPE_TUTOR:
            # Get all matches for tutor
            matches_ref = db.collection('matches').where('tutor_id', '==', user_id).stream()
            for doc in matches_ref:
                match_data = doc.to_dict()
                match_data['id'] = doc.id
                
                # Fetch student details
                student_doc = db.collection('students').document(match_data['student_id']).get()
                if student_doc.exists:
                    student_data = student_doc.to_dict()
                    match_data['other_name'] = student_data.get('fullName') or student_data.get('name', 'Unknown')
                    match_data['other_grade'] = student_data.get('grade', 'Unknown')
                    match_data['other_subjects'] = student_data.get('subjects', [])
                    match_data['other_id'] = match_data['student_id']
                
                # Categorize by status
                if match_data.get('status') == 'pending_tutor':
                    # Student requested tutor - incoming for tutor
                    incoming_requests.append(match_data)
                elif match_data.get('status') == 'pending_student':
                    # Tutor requested student - sent by tutor
                    sent_requests.append(match_data)
                elif match_data.get('status') == 'active':
                    active_connections.append(match_data)
    
    return render_template('dashboard.html', 
                         user_type=user_type,
                         user_name=user_name,
                         user_email=user_email,
                         profile_completed=profile_completed,
                         profile_status=profile_status,
                         incoming_requests=incoming_requests,
                         sent_requests=sent_requests,
                         active_connections=active_connections)

@app.route('/search')
@login_required
def search_tutors():
    """Search for tutors with compatibility matching"""
    user_id = session.get('user_id')
    user_type = session.get('user_type')
    
    # Only students can search for now
    if user_type != USER_TYPE_STUDENT:
        return redirect(url_for('dashboard'))
        
    # Get student profile for matching
    student_ref = db.collection('students').document(user_id)
    student_doc = student_ref.get()
    if not student_doc.exists:
        return redirect(url_for('complete_profile'))
        
    student_profile = student_doc.to_dict()
    
    # Get filters from query params
    subject_filter = request.args.getlist('subject')
    mode_filter = request.args.getlist('mode')
    search_query = request.args.get('q', '').lower()
    
    # Fetch tutors
    tutors_ref = db.collection('tutors')
    tutors_docs = tutors_ref.stream()
    
    results = []
    for doc in tutors_docs:
        tutor = doc.to_dict()
        tutor['id'] = doc.id
        
        # Skip incomplete profiles
        if not tutor.get('profile_completed'):
            continue
            
        # Apply filters
        if subject_filter:
            tutor_subjects = set(tutor.get('subjects', []))
            if not set(subject_filter).intersection(tutor_subjects):
                continue
                
        if mode_filter:
            if tutor.get('preferredMode') not in mode_filter and tutor.get('preferredMode') != 'Both':
                continue
        
        # Apply Search Query (Name or Subject)
        if search_query:
            name_match = search_query in tutor.get('fullName', '').lower()
            subject_match = any(search_query in s.lower() for s in tutor.get('subjects', []))
            if not (name_match or subject_match):
                continue

        # Calculate score
        score = calculate_compatibility(student_profile, tutor)
        tutor['match_score'] = score
        
        results.append(tutor)
        
    # Sort by score descending
    results.sort(key=lambda x: x['match_score'], reverse=True)
    
    return render_template('search.html', 
                         tutors=results, 
                         user_name=session.get('user_name'),
                         user_initials=session.get('user_name', 'U')[0],
                         search_query=search_query)

@app.route('/search/students')
@login_required
def search_students():
    """Tutors search for students"""
    user_id = session.get('user_id')
    user_type = session.get('user_type')
    
    # Only tutors can search for students
    if user_type != USER_TYPE_TUTOR:
        return redirect(url_for('dashboard'))
        
    # Get tutor profile
    tutor_ref = db.collection('tutors').document(user_id)
    tutor_doc = tutor_ref.get()
    if not tutor_doc.exists:
        return redirect(url_for('complete_profile'))
        
    tutor_profile = tutor_doc.to_dict()
    
    # Get filters from query params
    subject_filter = request.args.getlist('subject')
    search_query = request.args.get('q', '').lower()
    
    # Fetch students
    students_ref = db.collection('students')
    students_docs = students_ref.stream()
    
    results = []
    for doc in students_docs:
        student = doc.to_dict()
        student['id'] = doc.id
        
        # Skip incomplete or inactive profiles
        if not student.get('profile_completed'):
            continue
        if student.get('profile_status') != 'active':
            continue
            
        # Apply filters
        if subject_filter:
            student_subjects = set(student.get('subjects', []))
            if not set(subject_filter).intersection(student_subjects):
                continue
        
        # Apply Search Query
        if search_query:
            name_match = search_query in student.get('fullName', '').lower()
            subject_match = any(search_query in s.lower() for s in student.get('subjects', []))
            if not (name_match or subject_match):
                continue

        # Calculate compatibility score
        score = calculate_compatibility(student, tutor_profile)
        student['match_score'] = score
        
        results.append(student)
        
    # Sort by score descending
    results.sort(key=lambda x: x['match_score'], reverse=True)
    
    return render_template('search_students.html', 
                         students=results, 
                         user_name=session.get('user_name'),
                         user_initials=session.get('user_name', 'U')[0],
                         search_query=search_query)

@app.route('/tutor/<tutor_id>')
@login_required
def view_tutor_profile(tutor_id):
    """View a tutor's public profile"""
    tutor_ref = db.collection('tutors').document(tutor_id)
    tutor_doc = tutor_ref.get()
    
    if tutor_doc.exists:
        profile_data = tutor_doc.to_dict()
        profile_data['id'] = tutor_id
        return render_template('view_profile.html', 
                             user_type='tutor',
                             profile=profile_data,
                             is_public_view=True)
    else:
        return "Tutor not found", 404

@app.route('/student/<student_id>')
@login_required
def view_student_profile(student_id):
    """View a student's public profile"""
    student_ref = db.collection('students').document(student_id)
    student_doc = student_ref.get()
    
    if student_doc.exists:
        profile_data = student_doc.to_dict()
        profile_data['id'] = student_id
        return render_template('view_profile.html', 
                             user_type='student',
                             profile=profile_data,
                             is_public_view=True)
    else:
        return "Student not found", 404

@app.route('/api/match/request', methods=['POST'])
@api_login_required
def send_match_request():
    """Send a match request from student to tutor or vice versa"""
    try:
        user_id = session.get('user_id')
        user_type = session.get('user_type')
        data = request.get_json()
        
        target_id = data.get('target_id')
        target_type = data.get('target_type')  # 'student' or 'tutor'
        message = data.get('message', '')
        
        if not target_id or not target_type:
            return jsonify({'error': 'Missing required fields'}), 400
            
        # Validate the request makes sense
        if user_type == USER_TYPE_STUDENT and target_type != 'tutor':
            return jsonify({'error': 'Students can only request tutors'}), 400
        if user_type == USER_TYPE_TUTOR and target_type != 'student':
            return jsonify({'error': 'Tutors can only request students'}), 400
            
        # Check if a match already exists
        if user_type == USER_TYPE_STUDENT:
            existing = db.collection('matches').where('student_id', '==', user_id).where('tutor_id', '==', target_id).get()
        else:
            existing = db.collection('matches').where('tutor_id', '==', user_id).where('student_id', '==', target_id).get()
            
        if len(list(existing)) > 0:
            return jsonify({'error': 'A connection already exists with this user'}), 400
            
        # Create match document
        match_ref = db.collection('matches').document()
        
        if user_type == USER_TYPE_STUDENT:
            match_data = {
                'student_id': user_id,
                'tutor_id': target_id,
                'status': 'pending_tutor',  # Waiting for tutor to accept
                'requested_by': 'student',
                'message': message,
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP
            }
        else:  # Tutor requesting student
            match_data = {
                'student_id': target_id,
                'tutor_id': user_id,
                'status': 'pending_student',  # Waiting for student to accept
                'requested_by': 'tutor',
                'message': message,
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP
            }
            
        match_ref.set(match_data)
        
        return jsonify({'success': True, 'match_id': match_ref.id})
        
    except Exception as e:
        print(f"Match request error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/match/respond', methods=['POST'])
@api_login_required
def respond_to_match():
    """Accept or reject a match request"""
    try:
        user_id = session.get('user_id')
        user_type = session.get('user_type')
        data = request.get_json()
        
        match_id = data.get('match_id')
        action = data.get('action')  # 'accept' or 'reject'
        
        if not match_id or action not in ['accept', 'reject']:
            return jsonify({'error': 'Invalid request'}), 400
            
        match_ref = db.collection('matches').document(match_id)
        match_doc = match_ref.get()
        
        if not match_doc.exists:
            return jsonify({'error': 'Match not found'}), 404
            
        match_data = match_doc.to_dict()
        
        # Verify user is the one being requested
        if user_type == USER_TYPE_STUDENT:
            if match_data.get('student_id') != user_id or match_data.get('status') != 'pending_student':
                return jsonify({'error': 'Unauthorized'}), 403
        elif user_type == USER_TYPE_TUTOR:
            if match_data.get('tutor_id') != user_id or match_data.get('status') != 'pending_tutor':
                return jsonify({'error': 'Unauthorized'}), 403
        else:
            return jsonify({'error': 'Invalid user type'}), 400
            
        if action == 'accept':
            new_status = 'active'
        else:
            new_status = 'rejected'
            
        match_ref.update({
            'status': new_status,
            'updated_at': firestore.SERVER_TIMESTAMP
        })
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Match response error: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/profile/complete')
@login_required
def complete_profile():
    """Profile completion form"""
    user_type = session.get('user_type')
    user_name = session.get('user_name')
    return render_template('complete_profile.html', user_type=user_type, user_name=user_name)

@app.route('/api/profile/complete', methods=['POST'])
@api_login_required
def submit_profile():
    """Handle profile completion submission"""
    try:
        user_id = session.get('user_id')
        user_type = session.get('user_type')
        data = request.get_json()
        
        # Input Validation Helper
        def get_int(key, default=0):
            try:
                return int(data.get(key, default))
            except (ValueError, TypeError):
                return default

        # Prepare profile data - Common fields
        profile_data = {
            'fullName': data.get('fullName'),
            'age': get_int('age'),
            'phone': data.get('phone'),
            'gender': data.get('gender'),
            'qualification': data.get('qualification'),
            'otherQualification': data.get('otherQualification', ''),
            'institution': data.get('institution'),
            'subjects': data.get('subjects', []),
            'city': data.get('city'),
            'state': data.get('state'),
            'preferredMode': data.get('preferredMode'),
            'bio': data.get('bio', ''),
            
            # PHASE 1: Schedule & Availability (Common)
            'availableDays': data.get('availableDays', []),
            'preferredTimeSlot': data.get('preferredTimeSlot', ''),
            
            # PHASE 2.1: Communication Preferences (Common)
            'commChannels': data.get('commChannels', []),
            
            'profile_completed': True,
            'profile_status': 'under_revision',  # Default status
            'profile_updated_at': firestore.SERVER_TIMESTAMP
        }
        
        # Add student-specific fields
        if user_type == USER_TYPE_STUDENT:
            profile_data['grade'] = data.get('grade', '')
            profile_data['learningStyle'] = data.get('learningStyle', '')
            
            # PHASE 1: Student fields
            profile_data['sessionFrequency'] = data.get('sessionFrequency', '')
            profile_data['sessionDuration'] = data.get('sessionDuration', '')
            profile_data['learningGoals'] = data.get('learningGoals', [])
            profile_data['academicPerformance'] = data.get('academicPerformance', '')
            profile_data['budgetRange'] = data.get('budgetRange', '')
            
            # PHASE 2.1: Student communication fields
            profile_data['responseExpectation'] = data.get('responseExpectation', '')
            profile_data['progressReportFreq'] = data.get('progressReportFreq', '')
            
            # PHASE 2.2: Student policy fields
            profile_data['cancellationFlexibility'] = data.get('cancellationFlexibility', '')
            profile_data['makeupPref'] = data.get('makeupPref', '')
            profile_data['trialPeriod'] = data.get('trialPeriod', '')
            
            # File Uploads
            profile_data['id_card_url'] = data.get('id_card_url', '')
        
        # Add tutor-specific fields
        if user_type == USER_TYPE_TUTOR:
            profile_data['experience'] = get_int('experience'),
            profile_data['headline'] = data.get('headline', '')
            profile_data['hourlyRate'] = get_int('hourlyRate'),
            profile_data['languages'] = data.get('languages', '')
            profile_data['portfolio'] = data.get('portfolio', '')
            
            # File Uploads
            profile_data['education_docs_url'] = data.get('education_docs_url', '')
            
            # PHASE 1: Tutor fields
            profile_data['weeklyAvailability'] = data.get('weeklyAvailability', '')
            profile_data['maxStudents'] = get_int('maxStudents'),
            profile_data['preferredLevels'] = data.get('preferredLevels', [])
            profile_data['demoClassPolicy'] = data.get('demoClassPolicy', '')
            profile_data['teachingMethodology'] = data.get('teachingMethodology', '')
            
            # PHASE 2.1: Tutor communication fields
            profile_data['responseCommitment'] = data.get('responseCommitment', '')
            profile_data['outOfSessionSupport'] = data.get('outOfSessionSupport', '')
            
            # PHASE 2.2: Tutor policy fields
            profile_data['cancellationPolicy'] = data.get('cancellationPolicy', '')
            profile_data['makeupPolicy'] = data.get('makeupPolicy', '')
            profile_data['paymentTerms'] = data.get('paymentTerms', '')
        
        # Update user document
        collection_name = f"{user_type}s"
        user_ref = db.collection(collection_name).document(user_id)
        user_ref.update(profile_data)
        
        print(f"Profile completed for {user_type}: {user_id}")
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Profile completion error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/profile/view')
@login_required
def view_profile():
    """View user profile"""
    user_id = session.get('user_id')
    user_type = session.get('user_type')
    
    collection_name = f"{user_type}s"
    user_ref = db.collection(collection_name).document(user_id)
    user_doc = user_ref.get()
    
    if user_doc.exists:
        profile_data = user_doc.to_dict()
        return render_template('view_profile.html', 
                             user_type=user_type,
                             profile=profile_data)
    else:
        return redirect(url_for('complete_profile'))

@app.route('/admin/view_profile/<user_type>/<user_id>')
@admin_required
def admin_view_profile(user_type, user_id):
    """Admin view user profile"""
    collection_name = f"{user_type}s"
    user_ref = db.collection(collection_name).document(user_id)
    user_doc = user_ref.get()
    
    if user_doc.exists:
        profile_data = user_doc.to_dict()
        return render_template('view_profile.html', 
                             user_type=user_type,
                             profile=profile_data,
                             is_admin_view=True)
    else:
        return "User not found", 404

@app.route('/profile/edit')
@login_required
def edit_profile():
    """Edit user profile"""
    user_id = session.get('user_id')
    user_type = session.get('user_type')
    user_name = session.get('user_name')
    
    collection_name = f"{user_type}s"
    user_ref = db.collection(collection_name).document(user_id)
    user_doc = user_ref.get()
    
    if user_doc.exists:
        profile_data = user_doc.to_dict()
        return render_template('complete_profile.html', 
                             user_type=user_type,
                             user_name=user_name,
                             profile=profile_data,
                             is_edit=True)
    else:
        return redirect(url_for('complete_profile'))

@app.route('/logout')
def logout():
    """Logout user"""
    session.clear()
    return redirect(url_for('home'))

@app.route('/api/user/profile')
@api_login_required
def get_profile():
    """Get user profile data"""
    try:
        user_id = session.get('user_id')
        user_type = session.get('user_type')
        collection_name = f"{user_type}s"
        
        user_ref = db.collection(collection_name).document(user_id)
        user_doc = user_ref.get()
        
        if user_doc.exists:
            return jsonify(user_doc.to_dict())
        else:
            return jsonify({'error': 'User not found'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/admin/logout')
def admin_logout():
    """Admin logout"""
    session.clear()
    return redirect(url_for('home'))

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    """Admin dashboard to manage users"""
    # Fetch all students
    students_ref = db.collection('students').stream()
    students = []
    student_map = {}
    for doc in students_ref:
        data = doc.to_dict()
        data['id'] = doc.id
        students.append(data)
        student_map[doc.id] = data
        
    # Fetch all tutors
    tutors_ref = db.collection('tutors').stream()
    tutors = []
    tutor_map = {}
    for doc in tutors_ref:
        data = doc.to_dict()
        data['id'] = doc.id
        tutors.append(data)
        tutor_map[doc.id] = data
        
    # Fetch all matches
    matches_ref = db.collection('matches').order_by('created_at', direction=firestore.Query.DESCENDING).stream()
    matches = []
    for doc in matches_ref:
        data = doc.to_dict()
        data['id'] = doc.id
        # Enrich with names
        student = student_map.get(data.get('student_id'))
        tutor = tutor_map.get(data.get('tutor_id'))
        data['student_name'] = student.get('name', 'Unknown') if student else 'Unknown'
        data['tutor_name'] = tutor.get('name', 'Unknown') if tutor else 'Unknown'
        matches.append(data)
        
    return render_template('admin_dashboard.html', 
                         students=students, 
                         tutors=tutors,
                         matches=matches)

@app.route('/api/admin/user/<user_id>/status', methods=['POST'])
@api_admin_required
def update_user_status(user_id):
    """Update user status (activate/deactivate)"""
    try:
        data = request.get_json()
        new_status = data.get('status')
        user_type = data.get('user_type') # 'student' or 'tutor'
        
        if not new_status or not user_type:
            return jsonify({'error': 'Missing required fields'}), 400
            
        collection_name = f"{user_type}s"
        user_ref = db.collection(collection_name).document(user_id)
        
        update_data = {
            'profile_status': new_status,
            'admin_updated_at': firestore.SERVER_TIMESTAMP
        }
        
        if new_status == 'active':
            update_data['profile_activated_at'] = firestore.SERVER_TIMESTAMP
            
        user_ref.update(update_data)
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Error updating user status: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/suggest', methods=['POST'])
@api_admin_required
def suggest_tutor():
    """Suggest a tutor to a student"""
    try:
        data = request.get_json()
        student_id = data.get('student_id')
        tutor_id = data.get('tutor_id')
        
        if not student_id or not tutor_id:
            return jsonify({'error': 'Missing required fields'}), 400
            
        # Get tutor details to store with suggestion
        tutor_ref = db.collection('tutors').document(tutor_id)
        tutor_doc = tutor_ref.get()
        
        if not tutor_doc.exists:
            return jsonify({'error': 'Tutor not found'}), 404
            
        tutor_data = tutor_doc.to_dict()
        
        # Add suggestion to student's profile
        student_ref = db.collection('students').document(student_id)
        
        suggestion = {
            'tutor_id': tutor_id,
            'tutor_name': tutor_data.get('name'),
            'tutor_email': tutor_data.get('email'),
            'suggested_at': firestore.SERVER_TIMESTAMP,
            'status': 'pending' # pending student action
        }
        
        # Use array_union to add to a list of suggestions
        student_ref.update({
            'suggested_tutors': firestore.ArrayUnion([suggestion])
        })
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Error suggesting tutor: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/upload', methods=['POST'])
@api_login_required
def upload_file():
    """Upload file to Firebase Storage"""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file part'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No selected file'}), 400
            
        if file:
            user_id = session.get('user_id')
            user_type = session.get('user_type')
            
            # Create unique filename
            timestamp = int(time.time())
            filename = f"{user_type}s/{user_id}/{timestamp}_{file.filename}"
            
            # Upload to Firebase Storage
            blob = bucket.blob(filename)
            blob.upload_from_file(file, content_type=file.content_type)
            blob.make_public()
            
            return jsonify({
                'success': True,
                'url': blob.public_url
            })
            
    except Exception as e:
        print(f"Upload error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/match/create', methods=['POST'])
@api_admin_required
def create_match():
    """Admin creates a match request"""
    try:
        data = request.get_json()
        student_id = data.get('student_id')
        tutor_id = data.get('tutor_id')
        admin_notes = data.get('notes', '')
        
        if not student_id or not tutor_id:
            return jsonify({'error': 'Missing required fields'}), 400
            
        # Create match document
        match_ref = db.collection('matches').document()
        match_data = {
            'student_id': student_id,
            'tutor_id': tutor_id,
            'status': 'pending_tutor',
            'admin_notes': admin_notes,
            'created_at': firestore.SERVER_TIMESTAMP,
            'updated_at': firestore.SERVER_TIMESTAMP
        }
        match_ref.set(match_data)
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Match creation error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/tutor/match/respond', methods=['POST'])
@api_login_required
def respond_match():
    """Tutor accepts or rejects a match"""
    try:
        data = request.get_json()
        match_id = data.get('match_id')
        action = data.get('action') # 'accept' or 'reject'
        
        if not match_id or action not in ['accept', 'reject']:
            return jsonify({'error': 'Invalid request'}), 400
            
        match_ref = db.collection('matches').document(match_id)
        match_doc = match_ref.get()
        
        if not match_doc.exists:
            return jsonify({'error': 'Match not found'}), 404
            
        # Verify tutor owns this match
        if match_doc.to_dict().get('tutor_id') != session.get('user_id'):
            return jsonify({'error': 'Unauthorized'}), 403
            
        new_status = 'tutor_accepted' if action == 'accept' else 'tutor_rejected'
        
        match_ref.update({
            'status': new_status,
            'updated_at': firestore.SERVER_TIMESTAMP
        })
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Match response error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/match/finalize', methods=['POST'])
@api_admin_required
def finalize_match():
    """Admin finalizes the match (activates it)"""
    try:
        data = request.get_json()
        match_id = data.get('match_id')
        action = data.get('action') # 'activate' or 'cancel'
        
        if not match_id or action not in ['activate', 'cancel']:
            return jsonify({'error': 'Invalid request'}), 400
            
        match_ref = db.collection('matches').document(match_id)
        
        new_status = 'active' if action == 'activate' else 'cancelled'
        
        match_ref.update({
            'status': new_status,
            'updated_at': firestore.SERVER_TIMESTAMP
        })
        
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"Match finalization error: {str(e)}")
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', 'False') == 'True'
    app.run(debug=debug_mode, host='0.0.0.0', port=5000)
