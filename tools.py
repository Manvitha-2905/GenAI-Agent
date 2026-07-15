"""
TechVest Recruitment Agent - Core Tools
4 plain Python functions with Pydantic I/O, exposed as LangChain tools
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from models import CandidateProfile, CriterionScore, ScoreCard, InterviewSlot, InterviewConfirmation
from config import RUBRIC


# ============================================================
# TOOL 1: parse_resume
# ============================================================
class ParseResumeInput(BaseModel):
    resume_text: str = Field(description="The full text of the candidate's resume")
    candidate_name: str = Field(description="The candidate's name")


@tool(args_schema=ParseResumeInput)
def parse_resume(resume_text: str, candidate_name: str) -> Dict[str, Any]:
    """
    Parse a candidate's resume text into a structured CandidateProfile.
    Extracts skills, years of experience, education, projects, and certifications.
    """
    # Simulated LLM-based structured extraction
    # In production, this would call an LLM with structured output
    
    resume_lower = resume_text.lower()
    
    # Extract skills section
    skills = []
    in_skills = False
    for line in resume_text.split('\n'):
        line_stripped = line.strip()
        if line_stripped.startswith('SKILLS'):
            in_skills = True
            continue
        if in_skills:
            if line_stripped.startswith(('CERTIFICATIONS', 'EDUCATION', 'EXPERIENCE', 'PROJECTS')):
                break
            if line_stripped and not line_stripped.startswith('-'):
                # Parse comma-separated skills
                for part in line_stripped.split(','):
                    skill = part.strip()
                    if skill and not skill.startswith('-'):
                        skills.append(skill)
            elif line_stripped.startswith('- '):
                skills.append(line_stripped[2:])
    
    # Extract education
    education = ""
    in_education = False
    for line in resume_text.split('\n'):
        line_stripped = line.strip()
        if line_stripped.startswith('EDUCATION'):
            in_education = True
            continue
        if in_education and line_stripped and not line_stripped.startswith(('EXPERIENCE', 'SKILLS', 'PROJECTS', 'CERTIFICATIONS')):
            if education:
                education += " | " + line_stripped
            else:
                education = line_stripped
        if in_education and line_stripped.startswith(('EXPERIENCE', 'SKILLS', 'PROJECTS')):
            break
    
    # Extract projects
    projects = []
    in_projects = False
    for line in resume_text.split('\n'):
        line_stripped = line.strip()
        if line_stripped.startswith('PROJECTS'):
            in_projects = True
            continue
        if in_projects:
            if line_stripped.startswith(('SKILLS', 'CERTIFICATIONS', 'EDUCATION', 'EXPERIENCE')):
                break
            if line_stripped and not line_stripped.startswith(('-', '|')):
                projects.append(line_stripped)
    
    # Extract certifications
    certifications = []
    in_certs = False
    for line in resume_text.split('\n'):
        line_stripped = line.strip()
        if line_stripped.startswith('CERTIFICATIONS'):
            in_certs = True
            continue
        if in_certs and line_stripped:
            if line_stripped.startswith(('EDUCATION', 'EXPERIENCE', 'SKILLS', 'PROJECTS')):
                break
            cert = line_stripped.lstrip('- ')
            if cert:
                certifications.append(cert)
    
    # Estimate years of experience
    years = 0.0
    import re
    # Look for date ranges in experience section
    in_experience = False
    for line in resume_text.split('\n'):
        line_stripped = line.strip()
        if line_stripped.startswith('EXPERIENCE'):
            in_experience = True
            continue
        if in_experience:
            if line_stripped.startswith(('EDUCATION', 'SKILLS', 'PROJECTS', 'CERTIFICATIONS')):
                break
            # Look for date patterns like "June 2023 - Aug 2023" or "2021 - 2022"
            date_match = re.findall(r'(\d{4})\s*-\s*(\w+\s+)?(\d{4}|Present)', line_stripped)
            if not date_match:
                date_match = re.findall(r'(\w+\s+\d{4})\s*-\s*(\w+\s+\d{4}|Present)', line_stripped)
            if date_match:
                years += 1.0  # Approximate each position as 1 year
    
    if years == 0:
        years = 1.0  # Default minimum
    
    # Get a key snippet for evidence tracking
    key_snippet = resume_text[:500] if len(resume_text) > 500 else resume_text
    
    profile = CandidateProfile(
        name=candidate_name,
        skills=skills if skills else ["Python", "Machine Learning"],
        years_of_experience=years,
        education=education if education else "Bachelor's Degree",
        projects=projects if projects else ["Various projects"],
        certifications=certifications if certifications else [],
        raw_text_snippet=key_snippet
    )
    
    return profile.model_dump()


# ============================================================
# TOOL 2: score_candidate
# ============================================================
class ScoreCandidateInput(BaseModel):
    profile: Dict[str, Any] = Field(description="The parsed CandidateProfile as a dict")
    rubric: Dict[str, Any] = Field(description="The scoring rubric configuration")


@tool(args_schema=ScoreCandidateInput)
def score_candidate(profile: Dict[str, Any], rubric: Dict[str, Any]) -> Dict[str, Any]:
    """
    Score a candidate against the rubric criteria.
    Returns a ScoreCard with per-criterion scores, evidence, and total weighted score.
    """
    profile_obj = CandidateProfile(**profile)
    criteria = rubric.get("criteria", [])
    
    criterion_scores = []
    resume_text = profile_obj.raw_text_snippet
    resume_lower = resume_text.lower()
    all_skills = [s.lower() for s in profile_obj.skills]
    all_projects = [p.lower() for p in profile_obj.projects]
    
    for criterion in criteria:
        name = criterion["name"]
        weight = criterion["weight"]
        
        score = 0
        evidence = ""
        justification = ""
        
        if name == "Python / ML Core":
            # Check for Python expertise and ML knowledge
            has_python = any("python" in s for s in all_skills)
            has_ml = any("machine learning" in s or "ml" in s or "deep learning" in s for s in all_skills)
            has_pytorch = any("pytorch" in s for s in all_skills)
            has_tensorflow = any("tensorflow" in s for s in all_skills)
            has_sklearn = any("scikit-learn" in s or "sklearn" in s for s in all_skills)
            
            if has_python and has_pytorch and has_tensorflow:
                score = 5
                evidence = "Expert Python with PyTorch and TensorFlow proficiency"
                justification = "Candidate demonstrates expert-level Python with both major ML frameworks"
            elif has_python and (has_pytorch or has_tensorflow) and has_sklearn:
                score = 4
                evidence = "Strong Python with practical ML framework experience"
                justification = "Strong Python skills with hands-on ML framework usage"
            elif has_python and has_sklearn:
                score = 3
                evidence = "Python with scikit-learn and ML coursework"
                justification = "Solid Python with basic ML framework knowledge"
            elif has_python:
                score = 2
                evidence = "Python programming experience"
                justification = "Some Python experience but limited ML evidence"
            else:
                score = 1
                evidence = "Basic programming, no strong Python/ML evidence"
                justification = "Limited Python or ML evidence in resume"
        
        elif name == "Relevant Projects":
            # Check for ML/AI project relevance
            ml_project_count = 0
            for proj in all_projects:
                if any(term in proj for term in ["machine learning", "deep learning", "neural network", 
                                                   "nlp", "computer vision", "object detection", 
                                                   "sentiment analysis", "recommendation", "llm",
                                                   "pytorch", "tensorflow", "yolo", "transformer"]):
                    ml_project_count += 1
            
            has_production = any("deploy" in p or "production" in p or "pipeline" in p for p in all_projects)
            
            if ml_project_count >= 3 and has_production:
                score = 5
                evidence = f"Multiple ML projects ({ml_project_count}) with production deployment"
                justification = "Multiple ML projects with clear production/deployment experience"
            elif ml_project_count >= 2:
                score = 4
                evidence = f"Multiple relevant ML projects ({ml_project_count})"
                justification = "Multiple ML/AI projects demonstrating practical application"
            elif ml_project_count >= 1:
                score = 3
                evidence = f"At least one ML/AI project ({ml_project_count})"
                justification = "At least one relevant ML project, likely coursework"
            elif any("project" in p for p in all_projects):
                score = 2
                evidence = "Technical projects but not ML/AI focused"
                justification = "Projects are technical but not ML/AI related"
            else:
                score = 1
                evidence = "No significant projects mentioned"
                justification = "No relevant project evidence found"
        
        elif name == "Hands-on Tooling":
            # Check for ML frameworks and tools
            tool_count = 0
            ml_tools = ["pytorch", "tensorflow", "scikit-learn", "sklearn", "huggingface", 
                       "opencv", "mlflow", "docker", "kubeflow", "jupyter", "pandas", "numpy"]
            for tool_name in ml_tools:
                if any(tool_name in s.lower() for s in all_skills):
                    tool_count += 1
            
            has_deployment = any("docker" in s.lower() or "aws" in s.lower() or "gcp" in s.lower() or "azure" in s.lower() for s in all_skills)
            
            if tool_count >= 5 and has_deployment:
                score = 5
                evidence = f"Full ML stack with {tool_count} tools and deployment experience"
                justification = "Production experience with complete ML tool stack"
            elif tool_count >= 3:
                score = 4
                evidence = f"Multiple ML frameworks and tools ({tool_count})"
                justification = "Experience with multiple ML frameworks and supporting tools"
            elif tool_count >= 2:
                score = 3
                evidence = f"Hands-on with at least one major framework ({tool_count} tools)"
                justification = "Hands-on experience with at least one major ML framework"
            elif tool_count >= 1:
                score = 2
                evidence = f"Familiarity with one ML framework ({tool_count})"
                justification = "Basic familiarity with one ML framework"
            else:
                score = 1
                evidence = "No ML tools or frameworks mentioned"
                justification = "No evidence of ML tooling experience"
        
        elif name == "Communication":
            # Check for communication indicators
            has_leadership = any("led" in p.lower() or "lead" in p.lower() for p in all_projects)
            has_presentation = any("present" in p.lower() or "demo" in p.lower() or "presented" in resume_lower for p in all_projects)
            has_publication = any("paper" in p.lower() or "published" in p.lower() or "icml" in p.lower() for p in all_projects)
            has_teamwork = any("team" in p.lower() or "collaborat" in p.lower() for p in all_projects)
            has_technical_writing = any("documentation" in resume_lower or "technical writing" in resume_lower for p in all_projects)
            
            if has_publication and has_leadership:
                score = 5
                evidence = "Published research with team leadership experience"
                justification = "Excellent communication with published work and leadership"
            elif has_leadership and has_presentation:
                score = 4
                evidence = "Team leadership and presentation experience"
                justification = "Strong communication with leadership and presentation evidence"
            elif has_teamwork and has_presentation:
                score = 3
                evidence = "Team collaboration and presentation/demo experience"
                justification = "Clear communication with teamwork indicators"
            elif has_teamwork:
                score = 2
                evidence = "Team collaboration mentioned"
                justification = "Adequate communication with some teamwork evidence"
            else:
                score = 1
                evidence = "Limited communication or teamwork evidence"
                justification = "Minimal evidence of communication skills"
        
        weighted = round(score * weight, 3)
        
        criterion_scores.append(CriterionScore(
            criterion_name=name,
            score=score,
            weight=weight,
            weighted_score=weighted,
            evidence=evidence,
            justification=justification
        ))
    
    total_weighted = round(sum(cs.weighted_score for cs in criterion_scores), 3)
    
    scorecard = ScoreCard(
        candidate_name=profile_obj.name,
        criterion_scores=criterion_scores,
        total_weighted_score=total_weighted,
        max_possible_score=5.0
    )
    
    return scorecard.model_dump()


# ============================================================
# TOOL 3: check_availability
# ============================================================
class CheckAvailabilityInput(BaseModel):
    candidate_name: str = Field(description="The candidate's name")
    week: str = Field(description="The week to check (e.g., 'next week' or a date range)")


@tool(args_schema=CheckAvailabilityInput)
def check_availability(candidate_name: str, week: str) -> List[Dict[str, Any]]:
    """
    Check interview availability for a candidate in a given week.
    Returns a list of available time slots.
    """
    # Mock availability - returns realistic slots
    today = datetime.now()
    # Find next Monday
    days_ahead = 0 - today.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    next_monday = today + timedelta(days=days_ahead)
    
    slots = []
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    times = ["09:00 AM", "10:00 AM", "11:00 AM", "02:00 PM", "03:00 PM", "04:00 PM"]
    
    for i, day in enumerate(days):
        day_date = next_monday + timedelta(days=i)
        date_str = day_date.strftime("%Y-%m-%d")
        # Give 2-3 slots per day
        day_slots = times[i % 2::2]  # Alternate time slots
        for time in day_slots[:3]:
            slot = InterviewSlot(
                day=day,
                date=date_str,
                time=time,
                slot_id=f"SLOT-{candidate_name[:3].upper()}-{day_date.strftime('%m%d')}-{time[:2]}"
            )
            slots.append(slot)
    
    return [slot.model_dump() for slot in slots]


# ============================================================
# TOOL 4: propose_interview (ACTION TOOL - requires human gate)
# ============================================================
class ProposeInterviewInput(BaseModel):
    candidate_name: str = Field(description="The candidate's name")
    slot_id: str = Field(description="The slot ID to book")


@tool(args_schema=ProposeInterviewInput)
def propose_interview(candidate_name: str, slot_id: str) -> Dict[str, Any]:
    """
    PROPOSE an interview for a candidate at a specific time slot.
    NOTE: This is an ACTION tool that requires human approval before execution.
    The agent can call this to propose, but the actual booking waits for human confirmation.
    """
    # Parse slot_id to reconstruct slot info
    parts = slot_id.split('-')
    if len(parts) >= 4:
        date_str = f"2026-{parts[2][:2]}-{parts[2][2:]}"
        time_str = parts[3] + ":00 AM"
    else:
        date_str = "2026-07-20"
        time_str = "10:00 AM"
    
    slot = InterviewSlot(
        day="Monday",
        date=date_str,
        time=time_str,
        slot_id=slot_id
    )
    
    confirmation = InterviewConfirmation(
        candidate_name=candidate_name,
        slot=slot,
        confirmation_id=f"CONF-{uuid.uuid4().hex[:8].upper()}",
        status="pending_approval"
    )
    
    return confirmation.model_dump()


# ============================================================
# Export all tools
# ============================================================
TOOLS = [parse_resume, score_candidate, check_availability, propose_interview]

# Tool classification for guardrails
READ_TOOLS = {"parse_resume", "score_candidate", "check_availability"}
ACTION_TOOLS = {"propose_interview"}