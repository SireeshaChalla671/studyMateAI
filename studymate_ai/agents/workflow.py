import logging
from google.adk.workflow import Workflow, node
from google.adk.events.event import Event
from google.adk.apps import App

from .nodes import (
    planner_agent,
    knowledge_agent,
    quiz_agent,
    progress_agent,
    recommendation_agent
)

logger = logging.getLogger(__name__)

@node
def route_action(node_input: dict) -> Event:
    """
    Main router node that takes the user action and directs
    the execution to the appropriate specialized agent.
    """
    action = node_input.get("action")
    payload = node_input.get("data", {})
    
    logger.info(f"Routing action: {action}")
    
    if action == "plan":
        return Event(output=payload, route="planner")
    elif action == "ask":
        return Event(output=payload, route="knowledge")
    elif action == "quiz":
        return Event(output=payload, route="quiz")
    elif action == "progress":
        return Event(output=payload, route="progress")
    elif action == "recommend":
        return Event(output=payload, route="recommend")
    else:
        raise ValueError(f"Unknown StudyMate AI action: {action}")

# Define the workflow graph structure
edges = [
    ("START", route_action),
    (route_action, {
        "planner": planner_agent,
        "knowledge": knowledge_agent,
        "quiz": quiz_agent,
        "progress": progress_agent,
        "recommend": recommendation_agent
    })
]

# Instantiate the main StudyMate AI workflow
studymate_workflow = Workflow(
    name="studymate_workflow",
    description="Unified workflow coordinating StudyMate AI agent operations.",
    input_schema=dict,
    output_schema=dict,
    edges=edges
)

# Instantiate the ADK Application
studymate_app = App(
    name="studymate_app",
    root_agent=studymate_workflow
)
