import os
from fastapi import FastAPI, UploadFile, File, HTTPException, Form, Depends, status
from pydantic import BaseModel
from typing import List
from io import BytesIO
import json
import pandas as pd
import numpy as np
import sys
from dotenv import load_dotenv
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

import urllib.parse
from datetime import datetime, timedelta

from fastapi.middleware.cors import CORSMiddleware
from openai import AzureOpenAI
from sklearn.metrics.pairwise import cosine_similarity
from PyPDF2 import PdfReader
import docx

# Load environment variables from .env file
load_dotenv()

# --- FastAPI App Initialization ---
app = FastAPI(title="Jade AI Talent Acquisition API")

# --- Configure CORS middleware ---
origins = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "null"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Azure OpenAI client setup ---
try:
    client = AzureOpenAI(
        api_key=os.getenv("AZURE_OPENAI_API_KEY"),
        azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
        api_version=os.getenv("AZURE_OPENAI_API_VERSION"),
    )
    EMBED_MODEL = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
    CHAT_MODEL = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT")
except Exception as e:
    raise RuntimeError(f"Failed to initialize Azure OpenAI client: {e}")

# --- Pydantic models for API responses ---
class Candidate(BaseModel):
    filename: str
    similarity: float
    standardized_json: dict = None

class ScreeningResponse(BaseModel):
    job_description: str
    top_candidates: List[Candidate]

# --- Authentication ---
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")
HARDCODED_USERNAME = "admin"
HARDCODED_PASSWORD = "password"

async def get_current_user(token: str = Depends(oauth2_scheme)):
    if token != "successful_login_token":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return HARDCODED_USERNAME

@app.post("/login")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    if form_data.username == HARDCODED_USERNAME and form_data.password == HARDCODED_PASSWORD:
        return {"access_token": "successful_login_token", "token_type": "bearer"}
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Incorrect username or password",
        headers={"WWW-Authenticate": "Bearer"},
    )

# --- Helper Functions ---
def read_pdf_from_bytes(file_bytes):
    """Extracts text from a PDF file."""
    text = ""
    try:
        pdf_reader = PyPDF2.PdfReader(BytesIO(file_bytes))
        for page in pdf_reader.pages:
            text += page.extract_text() + "\n"
    except Exception as e:
        print(f"Error reading PDF from bytes: {e}")
    return text

def read_docx_from_bytes(file_bytes):
    """Extracts text from a DOCX file."""
    text = ""
    try:
        doc = docx.Document(BytesIO(file_bytes))
        for para in doc.paragraphs:
            text += para.text + "\n"
    except Exception as e:
        print(f"Error reading DOCX from bytes: {e}")
    return text

def embed_text(text):
    """Generates an embedding for given text using the Azure OpenAI embedding model."""
    try:
        response = client.embeddings.create(
            model=EMBED_MODEL,
            input=text[:8000]
        )
        return response.data[0].embedding
    except Exception as e:
        print(f"Error creating embedding: {e}")
        return None

def standardize_resume(raw_resume_text):
    """
    Uses the Chat Model to standardize a resume by removing PII and reformatting to JSON.
    """
    prompt = (
        "You are an AI assistant specialized in human resources and resume formatting. "
        "Your task is to standardize a candidate's resume. You MUST follow these rules:\n"
        "1. Remove all personally identifiable information (PII), including phone numbers, "
        "email addresses, physical addresses, and links to personal websites or social media profiles.\n"
        "2. Correct any spelling or grammar errors.\n"
        "3. Reformat the content into a clean, easy-to-read JSON structure with the following keys: "
        "'name', 'summary', 'experience', 'education', and 'skills'. "
        "For 'experience' and 'education', use an array of objects.\n"
        "4. The response MUST be a valid JSON object. Do NOT include any extra text outside the JSON.\n\n"
        f"Here is the raw resume text to standardize:\n\n'{raw_resume_text}'"
    )
    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {"role": "system", "content": "You are a helpful assistant that outputs only JSON."},
                {"role": "user", "content": prompt}
            ]
        )
        standardized_json_str = response.choices[0].message.content.strip()
        standardized_data = json.loads(standardized_json_str)
        return standardized_data
    except json.JSONDecodeError as e:
        print(f"Error decoding JSON response from model: {e}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred during standardization: {e}")
        return None

# --- API Endpoints ---
@app.post("/screen_and_standardize/")
async def screen_and_standardize_resumes(
    job_description: str = Form(...),
    resumes: List[UploadFile] = File(...),
    current_user: str = Depends(get_current_user)
):
    """
    Screens and standardizes a list of uploaded resumes against a job description.
    """
    jd_vec = embed_text(job_description)
    if jd_vec is None:
        raise HTTPException(status_code=500, detail="Failed to embed job description.")

    resumes_data = []
    for resume in resumes:
        file_bytes = await resume.read()
        filename = resume.filename
        
        if filename.lower().endswith(".pdf"):
            text = read_pdf_from_bytes(file_bytes)
        elif filename.lower().endswith(".docx"):
            text = read_docx_from_bytes(file_bytes)
        else:
            continue
        
        if not text.strip():
            continue
        
        res_vec = embed_text(text)
        if res_vec is None:
            continue
            
        sim = cosine_similarity([jd_vec], [res_vec])[0][0]
        
        resumes_data.append({
            "filename": filename,
            "text": text,
            "similarity": sim
        })

    if not resumes_data:
        raise HTTPException(status_code=400, detail="No valid resumes were provided or processed.")
        
    df = pd.DataFrame(resumes_data).sort_values("similarity", ascending=False)
    
    top_candidates = []
    for index, row in df.iterrows():
        standardized_json = standardize_resume(row['text'])
        top_candidates.append({
            "filename": row['filename'],
            "similarity": row['similarity'],
            "standardized_json": standardized_json
        })
        if len(top_candidates) >= 5:
            break
            
    return ScreeningResponse(
        job_description=job_description,
        top_candidates=top_candidates
    )

@app.post("/schedule_interview/")
async def schedule_interview(
    candidate_name: str = Form(...),
    recruiter_name: str = Form(...),
    current_user: str = Depends(get_current_user)
):
    """
    Generates a draft email and Google Calendar URL for interview scheduling.
    """
    email_prompt = (
        f"Draft a professional and friendly email to a candidate named {candidate_name} "
        f"on behalf of the recruiter {recruiter_name}. The email should mention that "
        f"a calendar invite has been sent. Do not include any PII. "
        "The tone should be warm and encouraging."
    )
    email_response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[{"role": "user", "content": email_prompt}]
    )
    email_draft = email_response.choices[0].message.content.strip()
    
    event_details_prompt = (
        f"Generate a brief, professional description for a 45-minute Google Calendar invite. "
        f"The meeting is a follow-up interview for {candidate_name} with the recruiter {recruiter_name} "
        "at Jade Global. Mention that the interview will be held via Google Meet. "
        "Keep the tone professional and concise."
    )
    event_details_response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[{"role": "user", "content": event_details_prompt}]
    )
    event_details = event_details_response.choices[0].message.content.strip()

    now = datetime.now()
    start_time = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1, days=3)
    end_time = start_time + timedelta(minutes=45)
    
    date_format = "%Y%m%dT%H%M%S"
    dates_str = f"{start_time.strftime(date_format)}/{end_time.strftime(date_format)}"
    
    params = {
        'action': 'TEMPLATE',
        'text': f"Interview with {candidate_name} - Jade Global",
        'dates': dates_str,
        'details': event_details,
        'location': "Google Meet"
    }
    
    encoded_params = urllib.parse.urlencode(params)
    calendar_url = f"https://calendar.google.com/calendar/render?{encoded_params}"

    return {
        "status": "success",
        "email_draft": email_draft,
        "calendar_url": calendar_url
    }

@app.post("/suggest_panel/")
async def suggest_panel(
    job_description: str = Form(...),
    current_user: str = Depends(get_current_user)
):
    """
    Suggests a list of interviewers based on job description.
    """
    EMPLOYEES = [
        {"name": "Jane Doe", "skills": "Python, Machine Learning, AI, NLP, Azure"},
        {"name": "John Smith", "skills": "DevOps, Azure, Kubernetes, CI/CD"},
        {"name": "Emily White", "skills": "Data Science, Statistics, Power BI, SQL"},
        {"name": "Alex Chen", "skills": "Java, Spring Boot, Microservices, API Development"}
    ]

    jd_embedding = embed_text(job_description)
    
    if jd_embedding is None:
        raise HTTPException(status_code=500, detail="Failed to embed job description for panel suggestion.")

    panel_suggestions = []
    for emp in EMPLOYEES:
        emp_embedding = embed_text(emp["skills"])
        if emp_embedding is None:
            continue
        similarity = cosine_similarity([jd_embedding], [emp_embedding])[0][0]
        panel_suggestions.append({"name": emp["name"], "skills": emp["skills"], "similarity": similarity})

    panel_suggestions.sort(key=lambda x: x["similarity"], reverse=True)

    return {"suggestions": panel_suggestions}

@app.post("/generate_onboarding_message/")
async def generate_onboarding_message(
    candidate_name: str = Form(...),
    role: str = Form(...),
    current_user: str = Depends(get_current_user)
):
    """
    Generates a draft email for post-offer candidate engagement.
    """
    prompt = (
        f"You are a friendly HR assistant for Jade Global. Draft a short, "
        f"personalized welcome email for {candidate_name}, who has just "
        f"accepted the offer for the {role} position. The email should express "
        f"excitement for their joining, and provide a brief overview of "
        f"what to expect in the first week. The tone should be warm and encouraging. "
        "Do not include any PII like email addresses or phone numbers. "
        "Sign off as the 'Jade Global Talent Team'."
    )
    
    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {"role": "system", "content": "You are a professional email drafting assistant."},
                {"role": "user", "content": prompt}
            ],
        )
        email_draft = response.choices[0].message.content.strip()
        
        return {"status": "success", "email_draft": email_draft}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))