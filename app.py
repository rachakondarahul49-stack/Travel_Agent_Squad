"""FastAPI REST endpoints + Gradio UI, ready for Hugging Face Spaces.

Local:  python app.py   ->  UI at http://localhost:7860, API docs at /docs
"""
from __future__ import annotations

import gradio as gr
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

from travel_agents.contracts import TripRequest  # noqa: E402
from travel_agents.graph import get_app  # noqa: E402
from travel_agents.service import chat, decide, pick, plan  # noqa: E402
from travel_agents.ui import CSS, FORCE_LIGHT, THEME, build_demo  # noqa: E402

agent_app = get_app()
api = FastAPI(title="Travel Tutor API")


class PlanRequest(BaseModel):
    thread_id: str
    trip: TripRequest


class ChatRequest(BaseModel):
    thread_id: str
    message: str


class PickRequest(BaseModel):
    thread_id: str
    service_no: str  # flight number, train number or bus service code from the plan's transport results


class ApprovalRequest(BaseModel):
    thread_id: str
    approved: bool


@api.post("/plan")
def plan_endpoint(body: PlanRequest):
    return plan(agent_app, body.thread_id, body.trip)


@api.post("/chat")
def chat_endpoint(body: ChatRequest):
    """Free text in, e.g. "Hyderabad to Goa on 10 Jan for 3 days, 2 people, budget 40k".
    Returns NEEDS_INFO with a question, AWAITING_APPROVAL with the plan, or the booking result."""
    return chat(agent_app, body.thread_id, body.message)


@api.post("/pick")
def pick_endpoint(body: PickRequest):
    """Switch a plan that is waiting for approval to another flight, train or bus.
    The budget and summary are updated; the plan still needs /approve."""
    try:
        return pick(agent_app, body.thread_id, body.service_no)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api.post("/approve")
def approve_endpoint(body: ApprovalRequest):
    try:
        return decide(agent_app, body.thread_id, body.approved)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------- Gradio UI (see travel_agents/ui.py) ----------------
demo = build_demo(agent_app)
app = gr.mount_gradio_app(api, demo, path="/", theme=THEME, css=CSS, js=FORCE_LIGHT)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=7860)
