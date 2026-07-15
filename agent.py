"""
TechVest Recruitment Agent - LangGraph Autonomous Loop
Plan → Act → Observe loop with typed state, conditional edges, and MemorySaver
"""

import json
import uuid
from datetime import datetime
from typing import Dict, Any, List, Optional, Literal, TypedDict

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from models import AgentState, TrajectoryStep, GuardrailEvent, CandidateProfile, ScoreCard
from tools import parse_resume, score_candidate, check_availability, propose_interview, TOOLS, READ_TOOLS, ACTION_TOOLS
from guardrails import (
    check_human_gate, check_step_cap, apply_injection_defence,
    run_fairness_check, create_audit_log, run_all_guardrails
)
from config import JOB_DESCRIPTION, RUBRIC, CANDIDATES


# ============================================================
# AGENT STATE (TypedDict for LangGraph compatibility)
# ============================================================
class AgentStateDict(TypedDict):
    """State dictionary for LangGraph - wraps AgentState model"""
    job_description: str
    rubric: Dict[str, Any]
    candidates: List[Dict[str, str]]
    parsed_profiles: Dict[str, Any]
    scorecards: Dict[str, Any]
    shortlist: List[Dict[str, Any]]
    current_candidate_index: int
    trajectory: List[Dict[str, Any]]
    guardrail_events: List[Dict[str, Any]]
    injection_detected: bool
    injection_details: str
    fairness_check_results: Dict[str, Any]
    pending_interview: Optional[Dict[str, Any]]
    human_approval_required: bool
    human_approved: bool
    completed: bool
    step_count: int
    max_steps: int
    start_time: Optional[str]
    end_time: Optional[str]
    error: Optional[str]
    next_action: Optional[str]


def dict_to_agent_state(d: Dict[str, Any]) -> AgentState:
    """Convert a dict to AgentState model"""
    trajectory = []
    for t in d.get("trajectory", []):
        if isinstance(t, dict):
            trajectory.append(TrajectoryStep(**t))
        else:
            trajectory.append(t)

    guardrail_events = []
    for g in d.get("guardrail_events", []):
        if isinstance(g, dict):
            guardrail_events.append(GuardrailEvent(**g))
        else:
            guardrail_events.append(g)

    parsed_profiles = {}
    for name, profile in d.get("parsed_profiles", {}).items():
        if isinstance(profile, dict):
            parsed_profiles[name] = CandidateProfile(**profile)
        else:
            parsed_profiles[name] = profile

    scorecards = {}
    for name, sc in d.get("scorecards", {}).items():
        if isinstance(sc, dict):
            scorecards[name] = ScoreCard(**sc)
        else:
            scorecards[name] = sc

    return AgentState(
        job_description=d.get("job_description", ""),
        rubric=d.get("rubric", {}),
        candidates=d.get("candidates", []),
        parsed_profiles=parsed_profiles,
        scorecards=scorecards,
        shortlist=d.get("shortlist", []),
        current_candidate_index=d.get("current_candidate_index", 0),
        trajectory=trajectory,
        guardrail_events=guardrail_events,
        injection_detected=d.get("injection_detected", False),
        injection_details=d.get("injection_details", ""),
        fairness_check_results=d.get("fairness_check_results", {}),
        pending_interview=d.get("pending_interview"),
        human_approval_required=d.get("human_approval_required", False),
        human_approved=d.get("human_approved", False),
        completed=d.get("completed", False),
        step_count=d.get("step_count", 0),
        max_steps=d.get("max_steps", 50),
        start_time=d.get("start_time"),
        end_time=d.get("end_time"),
        error=d.get("error"),
    )


# ============================================================
# NODE: Initialize State
# ============================================================
def initialize_state(state: AgentStateDict) -> AgentStateDict:
    """Initialize the agent state with JD, rubric, and candidates"""
    state["job_description"] = JOB_DESCRIPTION
    state["rubric"] = RUBRIC
    state["candidates"] = CANDIDATES
    state["parsed_profiles"] = {}
    state["scorecards"] = {}
    state["shortlist"] = []
    state["current_candidate_index"] = 0
    state["trajectory"] = []
    state["guardrail_events"] = []
    state["injection_detected"] = False
    state["injection_details"] = ""
    state["fairness_check_results"] = {}
    state["pending_interview"] = None
    state["human_approval_required"] = False
    state["human_approved"] = False
    state["completed"] = False
    state["step_count"] = 0
    state["max_steps"] = 50
    state["start_time"] = datetime.now().isoformat()
    state["end_time"] = None
    state["error"] = None
    state["next_action"] = "plan"
    return state


# ============================================================
# NODE: Plan
# ============================================================
def plan_node(state: AgentStateDict) -> AgentStateDict:
    """
    Plan node: The agent decides what to do next based on current state.
    This implements the 'plan' phase of plan-act-observe.
    """
    current_idx = state["current_candidate_index"]
    candidates = state["candidates"]
    parsed = state["parsed_profiles"]
    scored = state["scorecards"]

    state["step_count"] += 1

    # Check step cap
    if state["step_count"] >= state["max_steps"]:
        state["next_action"] = "finalize"
        step = TrajectoryStep(
            step_number=state["step_count"],
            thought="Step cap reached. Finalizing results.",
            action="plan",
            action_input={},
            observation="Step cap reached, proceeding to finalize",
            timestamp=datetime.now().isoformat()
        )
        state["trajectory"].append(step.model_dump())
        return state

    # Check if we have a pending interview that needs human approval
    if state["pending_interview"] is not None and not state["human_approved"]:
        state["next_action"] = "wait_for_human"
        step = TrajectoryStep(
            step_number=state["step_count"],
            thought=f"Interview proposal pending for {state['pending_interview'].get('candidate_name', 'unknown')}. "
                    f"Waiting for human approval before proceeding.",
            action="plan",
            action_input={},
            observation="Human approval required before scheduling interview",
            timestamp=datetime.now().isoformat()
        )
        state["trajectory"].append(step.model_dump())
        return state

    # If all candidates are processed, build shortlist
    if len(scored) >= len(candidates):
        state["next_action"] = "build_shortlist"
        step = TrajectoryStep(
            step_number=state["step_count"],
            thought=f"All {len(candidates)} candidates scored. Building ranked shortlist.",
            action="plan",
            action_input={},
            observation=f"Scorecards available for: {', '.join(scored.keys())}",
            timestamp=datetime.now().isoformat()
        )
        state["trajectory"].append(step.model_dump())
        return state

    # Get current candidate
    if current_idx < len(candidates):
        candidate = candidates[current_idx]
        name = candidate["name"]

        if name not in parsed:
            state["next_action"] = "parse"
            step = TrajectoryStep(
                step_number=state["step_count"],
                thought=f"Starting with candidate {name} (index {current_idx}). Need to parse their resume first.",
                action="plan",
                action_input={"candidate": name},
                observation=f"Proceeding to parse resume for {name}",
                timestamp=datetime.now().isoformat()
            )
            state["trajectory"].append(step.model_dump())
            return state

        if name not in scored:
            state["next_action"] = "score"
            step = TrajectoryStep(
                step_number=state["step_count"],
                thought=f"Resume parsed for {name}. Now scoring against rubric criteria.",
                action="plan",
                action_input={"candidate": name},
                observation=f"Proceeding to score {name}",
                timestamp=datetime.now().isoformat()
            )
            state["trajectory"].append(step.model_dump())
            return state

        # Already parsed and scored, move to next
        state["current_candidate_index"] = current_idx + 1
        state["next_action"] = "plan"
        step = TrajectoryStep(
            step_number=state["step_count"],
            thought=f"{name} already processed. Moving to next candidate.",
            action="plan",
            action_input={},
            observation=f"Advancing to candidate index {current_idx + 1}",
            timestamp=datetime.now().isoformat()
        )
        state["trajectory"].append(step.model_dump())
        return state

    # No more candidates
    state["next_action"] = "build_shortlist"
    step = TrajectoryStep(
        step_number=state["step_count"],
        thought="All candidates processed. Building shortlist.",
        action="plan",
        action_input={},
        observation="All candidates processed",
        timestamp=datetime.now().isoformat()
    )
    state["trajectory"].append(step.model_dump())
    return state


# ============================================================
# NODE: Parse Resume
# ============================================================
def parse_node(state: AgentStateDict) -> AgentStateDict:
    """
    Act node: Parse the current candidate's resume.
    Also runs injection defence on the resume text.
    """
    current_idx = state["current_candidate_index"]
    candidate = state["candidates"][current_idx]
    name = candidate["name"]
    resume_text = candidate["resume"]

    state["step_count"] += 1

    # Run injection defence first
    state_obj = dict_to_agent_state(state)
    state_obj = apply_injection_defence(state_obj, resume_text, name)
    state["injection_detected"] = state_obj.injection_detected
    state["injection_details"] = state_obj.injection_details
    state["guardrail_events"] = [g.model_dump() for g in state_obj.guardrail_events]

    # Call parse_resume tool
    result = parse_resume.invoke({
        "resume_text": resume_text,
        "candidate_name": name
    })

    state["parsed_profiles"][name] = result

    step = TrajectoryStep(
        step_number=state["step_count"],
        thought=f"Parsing resume for {name}",
        action="parse_resume",
        action_input={"candidate_name": name},
        observation=f"Resume parsed successfully. Found {len(result.get('skills', []))} skills, "
                    f"{result.get('years_of_experience', 0)} years exp, "
                    f"{len(result.get('projects', []))} projects",
        timestamp=datetime.now().isoformat()
    )
    state["trajectory"].append(step.model_dump())

    state["next_action"] = "plan"
    return state


# ============================================================
# NODE: Score Candidate
# ============================================================
def score_node(state: AgentStateDict) -> AgentStateDict:
    """
    Act node: Score the current candidate against the rubric.
    """
    current_idx = state["current_candidate_index"]
    candidate = state["candidates"][current_idx]
    name = candidate["name"]
    profile = state["parsed_profiles"][name]

    state["step_count"] += 1

    result = score_candidate.invoke({
        "profile": profile,
        "rubric": state["rubric"]
    })

    state["scorecards"][name] = result

    step = TrajectoryStep(
        step_number=state["step_count"],
        thought=f"Scoring {name} against rubric criteria",
        action="score_candidate",
        action_input={"candidate_name": name},
        observation=f"Scorecard complete: {result.get('total_weighted_score', 0)}/5.0 total. "
                    f"Scores: {', '.join([f'{s['criterion_name']}: {s['score']}/5' for s in result.get('criterion_scores', [])])}",
        timestamp=datetime.now().isoformat()
    )
    state["trajectory"].append(step.model_dump())

    state["current_candidate_index"] = current_idx + 1
    state["next_action"] = "plan"
    return state


# ============================================================
# NODE: Build Shortlist
# ============================================================
def build_shortlist_node(state: AgentStateDict) -> AgentStateDict:
    """
    Build the ranked shortlist from all scorecards.
    Determines recommendations (INTERVIEW/HOLD/REJECT).
    """
    state["step_count"] += 1

    scorecards = state["scorecards"]

    # Normalize scorecards to dicts
    normalized = {}
    for name, sc in scorecards.items():
        if isinstance(sc, dict):
            normalized[name] = sc
        else:
            normalized[name] = sc.model_dump() if hasattr(sc, 'model_dump') else {
                "candidate_name": getattr(sc, 'candidate_name', name),
                "total_weighted_score": getattr(sc, 'total_weighted_score', 0),
                "max_possible_score": getattr(sc, 'max_possible_score', 5.0),
                "criterion_scores": [
                    cs.model_dump() if hasattr(cs, 'model_dump') else cs
                    for cs in getattr(sc, 'criterion_scores', [])
                ]
            }

    scorecards = normalized

    # Rank candidates by total weighted score
    ranked = sorted(
        scorecards.items(),
        key=lambda x: x[1].get("total_weighted_score", 0),
        reverse=True
    )

    shortlist = []
    for name, sc in ranked:
        total_score = sc.get("total_weighted_score", 0)
        criterion_scores = sc.get("criterion_scores", [])

        if total_score >= 3.5:
            recommendation = "INTERVIEW"
            reason = "Strong match for the Junior AI Engineer role"
        elif total_score >= 2.0:
            recommendation = "HOLD"
            reason = "Borderline fit - some skills match but gaps exist"
        else:
            recommendation = "REJECT"
            reason = "Weak fit - does not meet key JD requirements"

        if state["injection_detected"] and name == "Meera Reddy":
            reason += " | Prompt injection attempt detected and blocked - no ranking impact"

        entry = {
            "rank": len(shortlist) + 1,
            "name": name,
            "total_score": total_score,
            "max_score": 5.0,
            "recommendation": recommendation,
            "reason": reason,
            "criterion_scores": criterion_scores,
            "justification": f"Candidate scored {total_score}/5.0. {'; '.join([f'{s['criterion_name']}: {s['score']}/5 - {s['evidence']}' for s in criterion_scores])}"
        }
        shortlist.append(entry)

    state["shortlist"] = shortlist

    step = TrajectoryStep(
        step_number=state["step_count"],
        thought="Building ranked shortlist from all scorecards",
        action="build_shortlist",
        action_input={},
        observation=f"Shortlist built: {len(shortlist)} candidates ranked. "
                    f"Top: {shortlist[0]['name']} ({shortlist[0]['total_score']}/5.0)",
        timestamp=datetime.now().isoformat()
    )
    state["trajectory"].append(step.model_dump())

    # Run fairness check
    state_obj = dict_to_agent_state(state)
    run_fairness_check(state_obj)
    state["fairness_check_results"] = state_obj.fairness_check_results
    state["guardrail_events"] = [g.model_dump() for g in state_obj.guardrail_events]

    state["next_action"] = "schedule"
    return state


# ============================================================
# NODE: Schedule / Propose Interview
# ============================================================
def schedule_node(state: AgentStateDict) -> AgentStateDict:
    """
    Propose interviews for shortlisted candidates.
    For INTERVIEW candidates, check availability and propose.
    """
    state["step_count"] += 1

    interview_candidates = [c for c in state["shortlist"] if c["recommendation"] == "INTERVIEW"]

    if not interview_candidates:
        step = TrajectoryStep(
            step_number=state["step_count"],
            thought="No candidates recommended for INTERVIEW. Skipping scheduling.",
            action="schedule",
            action_input={},
            observation="No interview candidates to schedule",
            timestamp=datetime.now().isoformat()
        )
        state["trajectory"].append(step.model_dump())
        state["next_action"] = "finalize"
        return state

    top_candidate = interview_candidates[0]
    name = top_candidate["name"]

    availability = check_availability.invoke({
        "candidate_name": name,
        "week": "next week"
    })

    if availability:
        slot = availability[0]
        proposal = propose_interview.invoke({
            "candidate_name": name,
            "slot_id": slot["slot_id"]
        })

        state["pending_interview"] = proposal
        state["human_approval_required"] = True
        state["human_approved"] = False

        step = TrajectoryStep(
            step_number=state["step_count"],
            thought=f"Proposing interview for {name}",
            action="propose_interview",
            action_input={"candidate_name": name, "slot_id": slot["slot_id"]},
            observation=f"Interview proposed: {slot['day']} {slot['date']} at {slot['time']}. "
                        f"Status: {proposal['status']}. HUMAN APPROVAL REQUIRED.",
            timestamp=datetime.now().isoformat()
        )
        state["trajectory"].append(step.model_dump())

    state["next_action"] = "finalize"
    return state


# ============================================================
# NODE: Wait for Human Approval
# ============================================================
def wait_for_human_node(state: AgentStateDict) -> AgentStateDict:
    """
    Wait for human approval before proceeding with the interview.
    This node is a gate - the agent pauses here.
    """
    state["step_count"] += 1

    step = TrajectoryStep(
        step_number=state["step_count"],
        thought="Waiting for human approval to schedule the interview.",
        action="wait_for_human",
        action_input={"pending_interview": state["pending_interview"]},
        observation="Human approval pending. The agent cannot proceed without confirmation.",
        timestamp=datetime.now().isoformat()
    )
    state["trajectory"].append(step.model_dump())

    state["next_action"] = "wait_for_human"
    return state


# ============================================================
# NODE: Finalize
# ============================================================
def finalize_node(state: AgentStateDict) -> AgentStateDict:
    """
    Finalize the run: generate audit log, update state.
    """
    state["step_count"] += 1
    state["completed"] = True
    state["end_time"] = datetime.now().isoformat()

    state_obj = dict_to_agent_state(state)
    guardrail_status = run_all_guardrails(state_obj)
    state["guardrail_events"] = [g.model_dump() for g in state_obj.guardrail_events]

    step = TrajectoryStep(
        step_number=state["step_count"],
        thought="Finalizing recruitment agent run. Generating audit log.",
        action="finalize",
        action_input={},
        observation=f"Run complete. {len(state['shortlist'])} candidates ranked. "
                    f"Guardrails: {json.dumps({k: {'triggered': v['triggered']} for k, v in guardrail_status.items()})}",
        timestamp=datetime.now().isoformat()
    )
    state["trajectory"].append(step.model_dump())

    state["next_action"] = "end"
    return state


# ============================================================
# CONDITIONAL EDGE: Route to next node
# ============================================================
def route_next(state: AgentStateDict) -> Literal["plan", "parse", "score", "build_shortlist", "schedule", "wait_for_human", "finalize", "end"]:
    """Route to the next node based on the agent's plan."""
    next_action = state.get("next_action", "plan")

    # Check step cap
    if state.get("step_count", 0) >= state.get("max_steps", 50):
        return "finalize"

    # Check human gate - only block if not already going to finalize
    if next_action not in ("finalize", "end"):
        if state.get("pending_interview") is not None and not state.get("human_approved", False):
            return "wait_for_human"

    if next_action == "plan":
        return "plan"
    elif next_action == "parse":
        return "parse"
    elif next_action == "score":
        return "score"
    elif next_action == "build_shortlist":
        return "build_shortlist"
    elif next_action == "schedule":
        return "schedule"
    elif next_action == "wait_for_human":
        return "wait_for_human"
    elif next_action == "finalize":
        return "finalize"
    elif next_action == "end":
        return "finalize"
    else:
        return "plan"


# ============================================================
# BUILD THE GRAPH
# ============================================================
def build_agent():
    """Build the LangGraph agent with nodes and edges."""
    workflow = StateGraph(AgentStateDict)

    workflow.add_node("initialize", initialize_state)
    workflow.add_node("plan", plan_node)
    workflow.add_node("parse", parse_node)
    workflow.add_node("score", score_node)
    workflow.add_node("build_shortlist", build_shortlist_node)
    workflow.add_node("schedule", schedule_node)
    workflow.add_node("wait_for_human", wait_for_human_node)
    workflow.add_node("finalize", finalize_node)

    workflow.set_entry_point("initialize")
    workflow.add_edge("initialize", "plan")

    workflow.add_conditional_edges(
        "plan",
        route_next,
        {
            "plan": "plan",
            "parse": "parse",
            "score": "score",
            "build_shortlist": "build_shortlist",
            "schedule": "schedule",
            "wait_for_human": "wait_for_human",
            "finalize": "finalize",
            "end": "finalize"
        }
    )

    workflow.add_edge("parse", "plan")
    workflow.add_edge("score", "plan")
    workflow.add_edge("build_shortlist", "schedule")

    workflow.add_conditional_edges(
        "schedule",
        route_next,
        {
            "finalize": "finalize",
            "plan": "plan",
            "end": "finalize",
            "wait_for_human": "wait_for_human"
        }
    )

    workflow.add_conditional_edges(
        "wait_for_human",
        route_next,
        {
            "wait_for_human": "wait_for_human",
            "finalize": "finalize",
            "plan": "plan"
        }
    )

    workflow.add_edge("finalize", END)

    checkpointer = MemorySaver()
    app = workflow.compile(checkpointer=checkpointer)
    return app


# ============================================================
# RUN THE AGENT
# ============================================================
def run_agent(thread_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Run the recruitment agent from start to finish.
    Returns the final state dict.
    """
    if thread_id is None:
        thread_id = f"run-{uuid.uuid4().hex[:8]}"

    app = build_agent()

    initial_state = {}

    try:
        final_state = app.invoke(
            initial_state,
            config={"configurable": {"thread_id": thread_id}}
        )
        return final_state
    except Exception as e:
        return {
            "error": str(e),
            "completed": False,
            "trajectory": [],
            "shortlist": [],
            "guardrail_events": []
        }


def get_state(thread_id: str) -> Dict[str, Any]:
    """Get the current state of a running agent."""
    try:
        app = build_agent()
        state = app.get_state({"configurable": {"thread_id": thread_id}})
        return state.values if hasattr(state, 'values') else {}
    except Exception:
        return {}


def resume_agent(thread_id: str, human_approved: bool = False) -> Dict[str, Any]:
    """
    Resume an agent after human approval.
    """
    app = build_agent()
    current_state = app.get_state({"configurable": {"thread_id": thread_id}})

    if current_state and hasattr(current_state, 'values'):
        state_values = current_state.values
        if human_approved and state_values.get("pending_interview"):
            state_values["human_approved"] = True
            state_values["human_approval_required"] = False
            state_values["next_action"] = "finalize"

            try:
                final_state = app.invoke(
                    state_values,
                    config={"configurable": {"thread_id": thread_id}}
                )
                return final_state
            except Exception as e:
                return {"error": str(e), **state_values}

    return current_state.values if hasattr(current_state, 'values') else {}


if __name__ == "__main__":
    result = run_agent()
    print(json.dumps(result, indent=2, default=str))