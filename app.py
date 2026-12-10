"""FastAPI REST endpoints + Gradio UI, ready for Hugging Face Spaces.

Local:  python app.py   ->  UI at http://localhost:7860, API docs at /docs
Every page and endpoint needs a signed-in user (sign up / sign in at /login),
see travel_agents/auth.py.
"""
from __future__ import annotations

import os

import gradio as gr
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

load_dotenv()

# Free Hugging Face Gradio Spaces now run only on "ZeroGPU" hardware, which refuses to
# start an app that has no @spaces.GPU function. Travel Tutor needs no GPU (Gemini runs
# in Google's cloud), so this function is never called. `spaces` exists only on Spaces.
try:
    import spaces

    @spaces.GPU
    def _zerogpu_placeholder() -> None:
        """Never called; only lets the app start on ZeroGPU hardware."""
except ImportError:
    pass

from travel_agents.auth import Auth, AuthMiddleware, add_auth_routes, scoped  # noqa: E402
from travel_agents.contracts import TripRequest  # noqa: E402
from travel_agents.graph import get_app  # noqa: E402
from travel_agents.service import chat, decide, pick, plan  # noqa: E402
from travel_agents.ui import CSS, FORCE_LIGHT, THEME, build_demo  # noqa: E402
from travel_agents.userdata import UserData  # noqa: E402

agent_app = get_app()
api = FastAPI(title="Travel Tutor API")
auth = Auth()
user_data = UserData(os.getenv("DATABASE_URL"))  # booking history + reply language, next to the users table
add_auth_routes(api, auth)


def _thread(request: Request, thread_id: str) -> str:
    return scoped(request.state.user, thread_id)


def _out(result: dict, thread_id: str) -> dict:
    return {**result, "thread_id": thread_id}


class PlanRequest(BaseModel):
    thread_id: str
    trip: TripRequest
    language: str | None = None  # English, Hindi or Telugu; default: the user's saved language


class ChatRequest(BaseModel):
    thread_id: str
    message: str
    language: str | None = None  # English, Hindi or Telugu; default: the user's saved language


class LanguageRequest(BaseModel):
    language: str


class PickRequest(BaseModel):
    thread_id: str
    service_no: str  # flight number, train number or bus service code from the plan's transport results


class ApprovalRequest(BaseModel):
    thread_id: str
    approved: bool


def _language(request: Request, asked: str | None) -> str:
    return asked or user_data.language(request.state.user)


@api.post("/plan")
def plan_endpoint(body: PlanRequest, request: Request):
    return _out(plan(agent_app, _thread(request, body.thread_id), body.trip, language=_language(request, body.language)),
                body.thread_id)


@api.post("/chat")
def chat_endpoint(body: ChatRequest, request: Request):
    """Free text in, e.g. "Hyderabad to Goa on 10 Jan for 3 days, 2 people, budget 40k".
    Returns NEEDS_INFO with a question, AWAITING_APPROVAL with the plan, or the booking result.
    Once a plan exists on the thread, messages like "make it 3 days" change that plan."""
    return _out(chat(agent_app, _thread(request, body.thread_id), body.message, language=_language(request, body.language),
                     user=request.state.user, store=user_data), body.thread_id)


@api.post("/pick")
def pick_endpoint(body: PickRequest, request: Request):
    """Switch a plan that is waiting for approval to another flight, train or bus.
    The budget and summary are updated; the plan still needs /approve."""
    try:
        return _out(pick(agent_app, _thread(request, body.thread_id), body.service_no), body.thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api.post("/approve")
def approve_endpoint(body: ApprovalRequest, request: Request):
    try:
        return _out(decide(agent_app, _thread(request, body.thread_id), body.approved, user=request.state.user,
                           store=user_data), body.thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api.get("/bookings")
def bookings_endpoint(request: Request):
    """The signed-in user's booked trips, newest first."""
    return {"bookings": user_data.bookings(request.state.user)}


@api.get("/language")
def get_language_endpoint(request: Request):
    return {"language": user_data.language(request.state.user)}


@api.put("/language")
def set_language_endpoint(body: LanguageRequest, request: Request):
    """Save the reply language (English, Hindi or Telugu) for the signed-in user."""
    return {"language": user_data.set_language(request.state.user, body.language)}


# ---------------- Gradio UI (see travel_agents/ui.py) ----------------
demo = build_demo(agent_app, user_data)
app = gr.mount_gradio_app(api, demo, path="/", theme=THEME, css=CSS, js=FORCE_LIGHT, ssr_mode=False,
                          auth_dependency=auth.user_from_request)
app.add_middleware(AuthMiddleware, auth=auth)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=7860)
