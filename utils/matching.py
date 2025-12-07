def calculate_compatibility(student_profile, tutor_profile):
    """
    Calculate a compatibility score (0-100) between a student and a tutor
    based on Phase 1 & 2 profile fields.
    """
    score = 0
    max_score = 100
    
    # 1. Subject Match (Critical) - 30 points
    student_subjects = set(student_profile.get('subjects', []))
    tutor_subjects = set(tutor_profile.get('subjects', []))
    
    # Check if they have ANY common subjects
    common_subjects = student_subjects.intersection(tutor_subjects)
    if common_subjects:
        score += 30
    else:
        # If no common subjects, compatibility is very low
        return 10 
        
    # 2. Budget Match - 20 points
    student_budget = student_profile.get('budgetRange', '')
    tutor_rate = tutor_profile.get('hourlyRate', 0)
    
    budget_match = False
    if student_budget == 'Under 200' and tutor_rate <= 200: budget_match = True
    elif student_budget == '200-500' and 200 <= tutor_rate <= 500: budget_match = True
    elif student_budget == '500-1000' and 500 <= tutor_rate <= 1000: budget_match = True
    elif student_budget == '1000-2000' and 1000 <= tutor_rate <= 2000: budget_match = True
    elif student_budget == '2000+' and tutor_rate >= 2000: budget_match = True
    elif student_budget == 'Flexible': budget_match = True
    
    if budget_match:
        score += 20
        
    # 3. Schedule Match - 15 points
    student_days = set(student_profile.get('availableDays', []))
    tutor_avail = set(tutor_profile.get('availableDays', [])) # Assuming tutor has this field too
    
    common_days = student_days.intersection(tutor_avail)
    if common_days:
        # Proportional score based on overlap
        overlap_ratio = len(common_days) / max(len(student_days), 1)
        score += int(15 * overlap_ratio)
        
    # 4. Mode Match - 10 points
    student_mode = student_profile.get('preferredMode', '')
    tutor_mode = tutor_profile.get('preferredMode', '')
    
    if student_mode == 'Both' or tutor_mode == 'Both' or student_mode == tutor_mode:
        score += 10
        
    # 5. Communication Match (Phase 2.1) - 10 points
    student_comms = set(student_profile.get('commChannels', []))
    tutor_comms = set(tutor_profile.get('commChannels', []))
    
    common_comms = student_comms.intersection(tutor_comms)
    if common_comms:
        score += 10
        
    # 6. Policy Match (Phase 2.2) - 15 points
    # Cancellation
    s_cancel = student_profile.get('cancellationFlexibility', '')
    t_cancel = tutor_profile.get('cancellationPolicy', '')
    
    if 'flexible' in s_cancel.lower() and 'flexible' in t_cancel.lower():
        score += 5
    elif 'strict' in s_cancel.lower() and '24-hour' in t_cancel.lower():
        score += 5
    else:
        score += 2 # Partial points
        
    # Makeup Sessions
    s_makeup = student_profile.get('makeupPref', '')
    t_makeup = tutor_profile.get('makeupPolicy', '')
    
    if 'must offer' in s_makeup.lower() and 'always offer' in t_makeup.lower():
        score += 5
    elif 'not needed' in s_makeup.lower():
        score += 5
    else:
        score += 2
        
    # Trial Period
    s_trial = student_profile.get('trialPeriod', '')
    t_demo = tutor_profile.get('demoClassPolicy', '')
    
    if 'trial' in s_trial.lower() and ('free demo' in t_demo.lower() or 'discounted' in t_demo.lower()):
        score += 5
    
    return min(score, 100)
