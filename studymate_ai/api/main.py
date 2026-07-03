import os
import json
import logging
import shutil
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Depends, UploadFile, File, Form, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from google.genai import types

from studymate_ai.database import init_db, get_db, User, Document, StudyPlan, StudyMilestone, QuizAttempt
from studymate_ai.agents import studymate_app, studymate_workflow
from google.adk.runners import InMemoryRunner
from studymate_ai.vectorstore import VectorStore


# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("studymate_api")

# Directories setup
UPLOAD_DIR = os.path.join(".", "data", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Initialize database
init_db()

# Create default student user if not exists
db = next(get_db())
try:
    default_user = db.query(User).filter(User.username == "student_user").first()
    if not default_user:
        default_user = User(username="student_user", email="student@studymate.ai")
        db.add(default_user)
        db.commit()
        db.refresh(default_user)
        logger.info("Default student user created.")
    else:
        logger.info("Default student user already exists.")
    DEFAULT_USER_ID = default_user.id
except Exception as e:
    db.rollback()
    logger.error(f"Error creating default user: {e}")
    DEFAULT_USER_ID = 1
finally:
    db.close()

# Initialize FastAPI and ADK runner
app = FastAPI(title="StudyMate AI API")
runner = InMemoryRunner(app=studymate_app)
vector_store = VectorStore()

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Helper function to run ADK workflow
async def run_workflow(action: str, payload: dict, session_id: str):
    # Ensure session is initialized
    existing = await runner.session_service.get_session(
        app_name=studymate_app.name, user_id="student_user", session_id=session_id
    )
    if existing is None:
        await runner.session_service.create_session(
            app_name=studymate_app.name, user_id="student_user", session_id=session_id
        )
        
    input_data = {"action": action, "data": payload}
    json_msg = json.dumps(input_data)
    
    events = []
    async for event in runner.run_async(
        user_id="student_user",
        session_id=session_id,
        new_message=types.Content(role="user", parts=[types.Part.from_text(text=json_msg)]),
    ):
        events.append(event)
    return events

# Endpoint: Document upload
@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
        
    file_path = os.path.join(UPLOAD_DIR, file.filename)
    try:
        # Save file to local disk
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        # Define collection name (bind to default user)
        collection_name = f"user_{DEFAULT_USER_ID}_collection"
        
        # Ingest PDF into VectorStore
        chunks_count = vector_store.ingest_pdf(file_path, collection_name)
        
        # Record in SQLite database
        doc = Document(
            user_id=DEFAULT_USER_ID,
            filename=file.filename,
            file_path=file_path,
            chroma_collection_name=collection_name
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        
        return {
            "status": "success",
            "document_id": doc.id,
            "filename": file.filename,
            "chunks_ingested": chunks_count
        }
    except Exception as e:
        db.rollback()
        logger.error(f"Error uploading document: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint: Create daily study plan
@app.post("/api/planner/create")
async def create_plan(payload: dict):
    session_id = f"plan_session_{DEFAULT_USER_ID}"
    data = {
        "user_id": DEFAULT_USER_ID,
        "goal": payload.get("goal"),
        "subjects": payload.get("subjects", []),
        "exam_date": payload.get("exam_date"),
        "daily_hours": float(payload.get("daily_hours", 2.0))
    }
    
    events = await run_workflow("plan", data, session_id)
    
    for event in events:
        if event.output:
            return event.output
            
    raise HTTPException(status_code=500, detail="Planner Agent failed to return a plan.")

# Endpoint: View active study plan & milestones
@app.get("/api/planner/view")
async def view_plan(db: Session = Depends(get_db)):
    plan = db.query(StudyPlan).filter(StudyPlan.user_id == DEFAULT_USER_ID).order_by(StudyPlan.created_at.desc()).first()
    if not plan:
        return {"status": "none", "message": "No active study plan found. Please create one."}
        
    milestones = db.query(StudyMilestone).filter(StudyMilestone.plan_id == plan.id).order_by(StudyMilestone.order).all()
    return {
        "status": "success",
        "plan_id": plan.id,
        "goal": plan.goal,
        "created_at": plan.created_at.isoformat(),
        "milestones": [
            {
                "id": m.id,
                "title": m.title,
                "description": m.description,
                "status": m.status,
                "order": m.order
            } for m in milestones
        ]
    }

# Endpoint: Ask AI Q&A (Knowledge Agent)
@app.post("/api/knowledge/ask")
async def ask_question(payload: dict):
    session_id = f"ask_session_{DEFAULT_USER_ID}"
    data = {
        "collection_name": f"user_{DEFAULT_USER_ID}_collection",
        "query": payload.get("query")
    }
    
    events = await run_workflow("ask", data, session_id)
    for event in events:
        if event.output:
            return event.output
            
    raise HTTPException(status_code=500, detail="Knowledge Agent failed to answer.")

# Endpoint: Generate Quiz (Quiz Agent)
@app.post("/api/quiz/generate")
async def generate_quiz(payload: dict):
    milestone_id = payload.get("milestone_id")
    session_id = f"quiz_session_{DEFAULT_USER_ID}_{milestone_id}"
    
    data = {
        "user_id": DEFAULT_USER_ID,
        "milestone_id": milestone_id,
        "collection_name": f"user_{DEFAULT_USER_ID}_collection"
    }
    
    events = await run_workflow("quiz", data, session_id)
    
    for event in events:
        if event.request_input:
            msg = json.loads(event.request_input.message)
            return {
                "status": "paused",
                "interrupt_id": event.request_input.interrupt_id,
                "quiz_id": msg.get("quiz_id"),
                "questions": msg.get("questions")
            }
        if event.output:
            return event.output
            
    raise HTTPException(status_code=500, detail="Quiz Agent failed to generate quiz.")

# Endpoint: Submit Quiz Answers (Quiz Agent resumption)
@app.post("/api/quiz/submit")
async def submit_quiz(payload: dict):
    milestone_id = payload.get("milestone_id")
    interrupt_id = payload.get("interrupt_id")
    answers = payload.get("answers")  # Dict of {question_id: selected_option}
    
    session_id = f"quiz_session_{DEFAULT_USER_ID}_{milestone_id}"
    
    # Resume the workflow
    events = []
    async for event in runner.run_async(
        user_id="student_user",
        session_id=session_id,
        resume_inputs={interrupt_id: json.dumps(answers)}
    ):
        events.append(event)
        
    for event in events:
        if event.output:
            return event.output
            
    raise HTTPException(status_code=500, detail="Quiz Agent failed to grade submissions.")

# Endpoint: Get Progress (Progress Agent)
@app.get("/api/progress")
async def get_progress():
    session_id = f"progress_session_{DEFAULT_USER_ID}"
    data = {"user_id": DEFAULT_USER_ID}
    
    events = await run_workflow("progress", data, session_id)
    for event in events:
        if event.output:
            return event.output
            
    raise HTTPException(status_code=500, detail="Progress Agent failed to compute analytics.")

# Endpoint: Get Recommendations (Recommendation Agent)
@app.get("/api/recommendations")
async def get_recommendations():
    session_id = f"recommendation_session_{DEFAULT_USER_ID}"
    data = {"user_id": DEFAULT_USER_ID}
    
    events = await run_workflow("recommend", data, session_id)
    for event in events:
        if event.output:
            return event.output
            
    raise HTTPException(status_code=500, detail="Recommendation Agent failed to generate recommendations.")

# Serve frontend static assets
FRONTEND_DIR = os.path.join(".", "frontend")
if os.path.exists(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    logger.warning("Frontend directory not found. Static files will not be served.")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
