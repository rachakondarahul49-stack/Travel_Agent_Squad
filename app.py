"""FastAPI REST endpoints + Gradio UI, ready for Hugging Face Spaces.

Local:  python app.py   ->  UI at http://localhost:7860, API docs at /docs
"""
from __future__ import annotations

from datetime import date

import gradio as gr
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

from travel_agents.contracts import TripRequest  # noqa: E402
from travel_agents.graph import get_app  # noqa: E402
from travel_agents.service import chat, decide, plan  # noqa: E402

agent_app = get_app()
api = FastAPI(title="Travel Agent Squad API")


class PlanRequest(BaseModel):
    thread_id: str
    trip: TripRequest


class ChatRequest(BaseModel):
    thread_id: str
    message: str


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


@api.post("/approve")
def approve_endpoint(body: ApprovalRequest):
    try:
        return decide(agent_app, body.thread_id, body.approved)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------- Gradio UI ----------------
def ui_plan(thread_id, origin, destination, start, end, travelers, budget, message):
    try:
        req = TripRequest(origin=origin, destination=destination, start_date=date.fromisoformat(start),
                          end_date=date.fromisoformat(end), travelers=int(travelers),
                          budget_inr=float(budget) if budget else None, raw_message=message)
    except Exception as exc:
        return f"Invalid input: {exc}", "ERROR"
    out = plan(agent_app, thread_id.strip(), req)
    return out["answer"], out["status"]


def ui_decide(thread_id, approved):
    try:
        out = decide(agent_app, thread_id.strip(), approved)
    except ValueError as exc:
        return str(exc), "ERROR"
    return f"```\n{out}\n```", out["status"]


def ui_chat(message, history, thread_id):
    out = chat(agent_app, (thread_id or "chat-001").strip(), message)
    if "answer" in out:
        return out["answer"]
    return f"Booking {out['status'].lower()}: {out.get('booking') or ''}"


with gr.Blocks(title="Travel Agent Squad") as demo:
    gr.Markdown("# Travel Agent Squad\nPlans your trip with 6 agents and waits for your approval before booking.")
    with gr.Tab("Chat"):
        chat_thread = gr.Textbox(label="Thread ID", value="chat-001")
        gr.ChatInterface(
            ui_chat,
            additional_inputs=[chat_thread],
            examples=[["Plan a relaxed veg trip from Hyderabad to Goa on 10 Jan for 3 days, 2 people, budget 40k", "chat-001"]],
        )
    with gr.Tab("Form"), gr.Row():
        with gr.Column():
            thread = gr.Textbox(label="Thread ID", value="trip-001")
            origin = gr.Textbox(label="From", value="Hyderabad")
            dest = gr.Textbox(label="To", value="Goa")
            start = gr.Textbox(label="Start date (YYYY-MM-DD)", value="2027-01-10")
            end = gr.Textbox(label="End date (YYYY-MM-DD)", value="2027-01-12")
            travelers = gr.Number(label="Travelers", value=2, precision=0)
            budget = gr.Number(label="Budget (INR)", value=40000)
            message = gr.Textbox(label="Preferences", value="Relaxed veg trip, love beaches and food", lines=2)
            plan_btn = gr.Button("Plan trip", variant="primary")
            with gr.Row():
                approve_btn = gr.Button("Approve booking", variant="stop")
                reject_btn = gr.Button("Reject")
        with gr.Column():
            status = gr.Label(label="Status", value="READY")
            output = gr.Markdown()

    plan_btn.click(ui_plan, [thread, origin, dest, start, end, travelers, budget, message], [output, status])
    approve_btn.click(lambda t: ui_decide(t, True), [thread], [output, status])
    reject_btn.click(lambda t: ui_decide(t, False), [thread], [output, status])

app = gr.mount_gradio_app(api, demo, path="/")

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=7860)
