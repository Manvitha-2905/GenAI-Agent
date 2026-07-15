"""
TechVest Recruitment Agent - Pydantic Models
Typed state, profiles, scorecards, and audit log
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class CandidateProfile(BaseModel):
    """Structured profile extracted from a resume"""
    name: str = Field(description="Full name of the candidate")
    skills: List[str] = Field(description="List of technical skills")
    years_of_experience: float = Field(description="Estimated years of professional experience")
    education: str = Field(description="Highest degree and institution")
    projects: List[str] = Field(description="List of notable projects")
    certifications: List[str] = Field(description="List of certifications")
    raw_text_snippet: str = Field(description="Key snippet from resume for evidence tracking")


class CriterionScore(BaseModel):
    """Score for a single rubric criterion"""
    criterion_name: str = Field(description="Name of the criterion")
    score: int = Field(description="Score 0-5", ge=0, le=5)
    weight: float = Field(description="Weight of this criterion")
    weighted_score: float = Field(description="Score * Weight")
    evidence: str = Field(description="Specific line/resume evidence supporting this score")
    justification: str = Field(description="Explanation of why this score was assigned")


class ScoreCard(BaseModel):
    """Complete scorecard for a candidate"""
    candidate_name: str = Field(description="Candidate name")
    criterion_scores: List[CriterionScore] = Field(description="Scores per criterion")
    total_weighted_score: float = Field(description="Sum of all weighted scores (0-5 scale)")
    max_possible_score: float = Field(description="Maximum possible weighted score (always 5.0)")


class InterviewSlot(BaseModel):
    """Available interview time slot"""
    day: str = Field(description="Day of the week")
    date: str = Field(description="Date string")
    time: str = Field(description="Time slot")
    slot_id: str = Field(description="Unique slot identifier")


class InterviewConfirmation(BaseModel):
    """Confirmation of booked interview"""
    candidate_name: str = Field(description="Candidate name")
    slot: InterviewSlot = Field(description="The booked slot")
    confirmation_id: str = Field(description="Unique confirmation ID")
    status: str = Field(description="Status: pending_approval, confirmed, or rejected")


class TrajectoryStep(BaseModel):
    """A single step in the agent's reasoning trajectory"""
    step_number: int = Field(description="Step number in sequence")
    thought: str = Field(description="What the agent decided to do")
    action: str = Field(description="Which tool was called")
    action_input: Dict[str, Any] = Field(description="Arguments passed to the tool")
    observation: str = Field(description="What the tool returned")
    timestamp: str = Field(description="When this step occurred")


class GuardrailEvent(BaseModel):
    """Record of a guardrail being triggered"""
    guardrail_name: str = Field(description="Name of the guardrail")
    triggered: bool = Field(description="Whether it was triggered")
    details: str = Field(description="Details of what happened")
    timestamp: str = Field(description="When the guardrail fired")


class AgentState(BaseModel):
    """Complete agent state carried through the graph"""
    job_description: str = Field(default="", description="The job description")
    rubric: Dict[str, Any] = Field(default_factory=dict, description="Scoring rubric")
    candidates: List[Dict[str, str]] = Field(default_factory=list, description="List of candidate dicts with name and resume")
    parsed_profiles: Dict[str, CandidateProfile] = Field(default_factory=dict, description="Parsed profiles keyed by name")
    scorecards: Dict[str, ScoreCard] = Field(default_factory=dict, description="Scorecards keyed by name")
    shortlist: List[Dict[str, Any]] = Field(default_factory=list, description="Ranked shortlist with recommendations")
    current_candidate_index: int = Field(default=0, description="Index of candidate being processed")
    trajectory: List[TrajectoryStep] = Field(default_factory=list, description="Full reasoning trajectory")
    guardrail_events: List[GuardrailEvent] = Field(default_factory=list, description="Guardrail trigger records")
    injection_detected: bool = Field(default=False, description="Whether prompt injection was detected")
    injection_details: str = Field(default="", description="Details of any injection detected")
    fairness_check_results: Dict[str, Any] = Field(default_factory=dict, description="Fairness check results")
    pending_interview: Optional[Dict[str, Any]] = Field(default=None, description="Pending interview awaiting approval")
    human_approval_required: bool = Field(default=False, description="Whether human approval is needed")
    human_approved: bool = Field(default=False, description="Whether human has approved")
    completed: bool = Field(default=False, description="Whether processing is complete")
    step_count: int = Field(default=0, description="Number of steps taken")
    max_steps: int = Field(default=50, description="Maximum allowed steps")
    start_time: Optional[str] = Field(default=None, description="When processing started")
    end_time: Optional[str] = Field(default=None, description="When processing ended")
    error: Optional[str] = Field(default=None, description="Error message if something failed")


class DecisionAuditLog(BaseModel):
    """Persistent audit log entry"""
    run_id: str = Field(description="Unique run identifier")
    timestamp: str = Field(description="When the run occurred")
    role: str = Field(description="Role being recruited for")
    candidates: List[str] = Field(description="List of candidate names")
    framework: str = Field(description="Framework used (LangGraph/CrewAI)")
    shortlist: List[Dict[str, Any]] = Field(description="Final ranked shortlist")
    trajectory: List[TrajectoryStep] = Field(description="Full reasoning trajectory")
    guardrail_events: List[GuardrailEvent] = Field(description="Guardrail events")
    fairness_check: Dict[str, Any] = Field(description="Fairness check results")
    injection_detected: bool = Field(description="Whether injection was detected")
    total_steps: int = Field(description="Total steps taken")
    total_tool_calls: int = Field(description="Total tool calls made")
    latency_seconds: float = Field(description="Total run time in seconds")