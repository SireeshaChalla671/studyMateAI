import json
import logging
from datetime import datetime, date
from google.adk.workflow import node
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google import genai

from studymate_ai.database import (
    SessionLocal, User, StudyPlan, StudyMilestone, 
    Quiz as DBQuiz, QuizAttempt as DBAttempt, LearningSession
)
from studymate_ai.vectorstore import VectorStore

logger = logging.getLogger(__name__)

# Initialize VectorStore and Gemini Client
vector_store = VectorStore()
genai_client = genai.Client()

@node
def planner_agent(node_input: dict) -> dict:
    """
    Planner Agent
    Creates a customized daily study plan based on subjects, exam date, and daily hours.
    Saves the plan and milestones to the SQLite database.
    """
    user_id = node_input.get("user_id")
    goal = node_input.get("goal")
    subjects = node_input.get("subjects")  # List of subjects
    exam_date_str = node_input.get("exam_date")  # YYYY-MM-DD
    daily_hours = node_input.get("daily_hours", 2.0)

    # Prompt Gemini to generate a day-by-day JSON schedule
    prompt = (
        f"You are the StudyMate AI Planner Agent.\n"
        f"Create a structured daily study plan for a student with the goal: '{goal}'.\n"
        f"Subjects: {', '.join(subjects)}\n"
        f"Exam Date: {exam_date_str}\n"
        f"Daily Study Hours: {daily_hours} hours\n\n"
        "Generate a daily day-by-day breakdown schedule. Output ONLY a valid JSON array of objects representing days. "
        "Each day object must have exactly these keys:\n"
        "- 'day_number': integer (1, 2, 3...)\n"
        "- 'topic': string (title of the topic)\n"
        "- 'description': string (what to cover)\n\n"
        "Do not include markdown blocks like ```json, return ONLY the raw JSON list."
    )

    response = genai_client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )
    
    clean_text = response.text.replace("```json", "").replace("```", "").strip()
    try:
        schedule = json.loads(clean_text)
    except Exception as e:
        logger.error(f"Failed to parse planner JSON: {e}. Text was: {clean_text}")
        # Fallback schedule
        schedule = [
            {"day_number": 1, "topic": "Introduction", "description": f"Overview of {goal}"},
            {"day_number": 2, "topic": "Core concepts", "description": f"Deep dive in {', '.join(subjects)}"}
        ]

    # Save to SQLite
    db = SessionLocal()
    try:
        # Create study plan
        plan = StudyPlan(
            user_id=user_id,
            goal=goal,
            syllabus_json=json.dumps(schedule)
        )
        db.add(plan)
        db.flush()  # Get plan.id

        # Create milestones
        for idx, day in enumerate(schedule):
            milestone = StudyMilestone(
                plan_id=plan.id,
                title=f"Day {day['day_number']}: {day['topic']}",
                description=day['description'],
                status="pending",
                order=idx + 1
            )
            db.add(milestone)
        db.commit()
        plan_id = plan.id
    except Exception as e:
        db.rollback()
        logger.error(f"Database error saving study plan: {e}")
        plan_id = None
    finally:
        db.close()

    return {
        "status": "success",
        "plan_id": plan_id,
        "schedule": schedule
    }

@node
def knowledge_agent(node_input: dict) -> dict:
    """
    Knowledge Agent
    Uses RAG (ChromaDB) and Gemini to answer student questions based on uploaded notes.
    """
    collection_name = node_input.get("collection_name")
    query = node_input.get("query")
    
    answer = vector_store.generate_answer(query, collection_name)
    return {"answer": answer}

@node
async def quiz_agent(ctx: Context, node_input: dict):
    """
    Quiz Agent
    Generates a quiz from ChromaDB vectors, prompts user for answers, grades them,
    and stores the scores.
    """
    user_id = node_input.get("user_id")
    milestone_id = node_input.get("milestone_id")
    collection_name = node_input.get("collection_name")
    interrupt_id = f"quiz_submission_{milestone_id}"

    db = SessionLocal()
    try:
        # 1. Check if quiz already exists for this milestone, or generate a new one
        existing_quiz = db.query(DBQuiz).filter(DBQuiz.milestone_id == milestone_id).first()
        
        if not existing_quiz:
            # Query ChromaDB context to base the quiz on actual notes
            milestone = db.query(StudyMilestone).filter(StudyMilestone.id == milestone_id).first()
            query_term = milestone.title if milestone else "study guide"
            context_chunks = vector_store.query_context(query_term, collection_name, limit=5)
            
            context_str = "\n\n".join([c["text"] for c in context_chunks]) if context_chunks else "General knowledge"

            # Prompt Gemini to generate 3 multiple choice questions
            prompt = (
                f"You are the StudyMate AI Quiz Agent.\n"
                f"Based on the following material, generate exactly 3 multiple choice questions. "
                f"Output ONLY a valid JSON array of objects representing questions. "
                f"Each object must have exactly these keys:\n"
                f"- 'id': integer (1, 2, 3)\n"
                f"- 'question': string\n"
                f"- 'options': array of 4 strings (A, B, C, D details)\n"
                f"- 'correct_option': string (either 'A', 'B', 'C', or 'D')\n\n"
                f"--- STUDY MATERIAL ---\n{context_str}\n\n"
                f"Do not include markdown formatting like ```json. Return ONLY the raw JSON list."
            )
            response = genai_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            clean_text = response.text.replace("```json", "").replace("```", "").strip()
            
            try:
                questions = json.loads(clean_text)
            except Exception as e:
                logger.error(f"Failed to parse quiz generator JSON: {e}. Text: {clean_text}")
                # Fallback questions
                questions = [
                    {
                        "id": 1,
                        "question": "What is the primary goal of study reviews?",
                        "options": ["A. Memorization", "B. Skill application", "C. Spaced repetition", "D. All of the above"],
                        "correct_option": "D"
                    }
                ]
            
            # Save new Quiz to SQLite
            new_quiz = DBQuiz(
                milestone_id=milestone_id,
                questions_json=json.dumps(questions)
            )
            db.add(new_quiz)
            db.commit()
            db.refresh(new_quiz)
            quiz = new_quiz
            questions_list = questions
        else:
            quiz = existing_quiz
            questions_list = json.loads(quiz.questions_json)

        # 2. Check if we need to pause for human submission input
        if not ctx.resume_inputs or interrupt_id not in ctx.resume_inputs:
            # Yield the questions to request user answers
            message = {
                "quiz_id": quiz.id,
                "questions": questions_list
            }
            yield RequestInput(interrupt_id=interrupt_id, message=json.dumps(message))
            return

        # 3. Retrieve user answers from resumption inputs
        user_submissions = ctx.resume_inputs[interrupt_id]  # Dict of {question_id: selected_option}
        if isinstance(user_submissions, str):
            user_submissions = json.loads(user_submissions)

        # 4. Grade the submissions
        correct_count = 0
        grading_details = []
        for q in questions_list:
            q_id = str(q["id"])
            user_ans = user_submissions.get(q_id, "").strip().upper()
            correct_ans = q["correct_option"].strip().upper()
            is_correct = user_ans == correct_ans
            if is_correct:
                correct_count += 1
            grading_details.append({
                "question_id": q["id"],
                "question": q["question"],
                "user_answer": user_ans,
                "correct_answer": correct_ans,
                "is_correct": is_correct
            })

        score_pct = (correct_count / len(questions_list)) * 100.0

        # Save Quiz Attempt in SQLite
        attempt = DBAttempt(
            quiz_id=quiz.id,
            user_id=user_id,
            score=score_pct,
            answers_json=json.dumps(grading_details)
        )
        db.add(attempt)

        # Update milestone completion status if passed (score >= 60%)
        if score_pct >= 60.0:
            milestone = db.query(StudyMilestone).filter(StudyMilestone.id == milestone_id).first()
            if milestone:
                milestone.status = "completed"

        db.commit()
        
        yield Event(output={
            "status": "graded",
            "score": score_pct,
            "details": grading_details
        })

    except Exception as e:
        db.rollback()
        logger.error(f"Error in Quiz Agent: {e}")
        yield Event(output={"status": "error", "message": str(e)})
    finally:
        db.close()

@node
def progress_agent(node_input: dict) -> dict:
    """
    Progress Agent
    Tracks completed milestones, quiz averages, study streaks, and active logs.
    """
    user_id = node_input.get("user_id")
    
    db = SessionLocal()
    try:
        # Get total milestones vs completed
        plan = db.query(StudyPlan).filter(StudyPlan.user_id == user_id).order_by(StudyPlan.created_at.desc()).first()
        
        total_milestones = 0
        completed_milestones = 0
        milestones_list = []
        if plan:
            milestones = db.query(StudyMilestone).filter(StudyMilestone.plan_id == plan.id).all()
            total_milestones = len(milestones)
            completed_milestones = sum(1 for m in milestones if m.status == "completed")
            milestones_list = [
                {"id": m.id, "title": m.title, "status": m.status, "description": m.description}
                for m in milestones
            ]

        # Calculate average quiz scores
        attempts = db.query(DBAttempt).filter(DBAttempt.user_id == user_id).all()
        avg_score = sum(a.score for a in attempts) / len(attempts) if attempts else 0.0
        
        # Calculate study streaks
        # Group dates of quiz attempts or milestone updates
        activity_dates = set()
        for a in attempts:
            activity_dates.add(a.taken_at.date())
        
        if plan:
            # Let's count plan updates too
            activity_dates.add(plan.created_at.date())

        streak = 0
        sorted_dates = sorted(list(activity_dates), reverse=True)
        today = date.today()
        
        # Check if they had activity today or yesterday to continue streak
        if sorted_dates:
            current_date = today
            if sorted_dates[0] < today - date.resolution:  # Older than yesterday
                streak = 0
            else:
                # Count consecutive days backwards
                for act_date in sorted_dates:
                    if act_date == current_date or act_date == current_date - date.resolution:
                        streak += 1
                        current_date = act_date
                    else:
                        break
                        
        stats = {
            "total_milestones": total_milestones,
            "completed_milestones": completed_milestones,
            "completion_percentage": (completed_milestones / total_milestones * 100.0) if total_milestones > 0 else 0.0,
            "average_quiz_score": avg_score,
            "study_streak": streak,
            "milestones": milestones_list,
            "quiz_attempts": [
                {"id": a.id, "score": a.score, "taken_at": a.taken_at.isoformat()}
                for a in attempts
            ]
        }
    finally:
        db.close()

    return stats

@node
def recommendation_agent(node_input: dict) -> dict:
    """
    Recommendation Agent
    Analyzes student progress statistics and generates intelligent review advice.
    """
    user_id = node_input.get("user_id")
    progress_data = node_input.get("progress_data")

    # If no progress data supplied, call Progress Agent first
    if not progress_data:
        progress_data = progress_agent({"user_id": user_id})

    milestones_summary = []
    for m in progress_data.get("milestones", []):
        milestones_summary.append(f"- {m['title']}: {m['status']}")

    quiz_attempts_summary = []
    for a in progress_data.get("quiz_attempts", []):
        quiz_attempts_summary.append(f"- Attempt Score: {a['score']}%")

    prompt = (
        f"You are the StudyMate AI Recommendation Agent.\n"
        f"Analyze the following student's learning progress and provide exactly 3 actionable, "
        f"personalized study recommendations (e.g. review a weak area, take a specific quiz, "
        f"celebrate a milestone, or adjust study hours).\n\n"
        f"--- STUDENT PROGRESS SUMMARY ---\n"
        f"Milestones Status:\n" + ("\n".join(milestones_summary) if milestones_summary else "No plans generated yet.") + "\n"
        f"Quiz History:\n" + ("\n".join(quiz_attempts_summary) if quiz_attempts_summary else "No quizzes attempted yet.") + "\n"
        f"Current Streak: {progress_data.get('study_streak', 0)} days\n\n"
        "Output ONLY a valid JSON array of strings containing the 3 recommendations. "
        "Do not include markdown tags like ```json. Return ONLY the raw JSON list of strings."
    )

    response = genai_client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )
    clean_text = response.text.replace("```json", "").replace("```", "").strip()
    try:
        recommendations = json.loads(clean_text)
    except Exception as e:
        logger.error(f"Failed to parse recommendations JSON: {e}. Text: {clean_text}")
        recommendations = [
            "Great start! Keep up the good work and maintain your study streak.",
            "Complete your next milestone to build your academic foundation.",
            "Review your incorrect quiz answers to reinforce difficult concepts."
        ]

    return {"recommendations": recommendations}
