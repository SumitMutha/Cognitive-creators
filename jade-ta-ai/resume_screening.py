import os
import pandas as pd
import numpy as np
from dotenv import load_dotenv
from openai import AzureOpenAI
from sklearn.metrics.pairwise import cosine_similarity
from PyPDF2 import PdfReader
import docx
import json
import sys

# Load environment variables from .env file
load_dotenv()

# --- Azure OpenAI client setup ---
# This client will be used for both chat and embeddings
try:
    client = AzureOpenAI(
        api_key=os.getenv("AZURE_OPENAI_API_KEY"),
        azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
        api_version=os.getenv("AZURE_OPENAI_API_VERSION"),
    )
    EMBED_MODEL = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
    CHAT_MODEL = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT")

except Exception as e:
    print(f"Error initializing Azure OpenAI client: {e}")
    sys.exit(1)

# --- Resume parsing helpers ---
def read_pdf(path):
    """Extracts text from a PDF file."""
    text = ""
    try:
        with open(path, "rb") as f:
            pdf = PdfReader(f)
            for page in pdf.pages:
                text += page.extract_text() + "\n"
    except Exception as e:
        print(f"Error reading PDF {path}: {e}")
    return text

def read_docx(path):
    """Extracts text from a DOCX file."""
    text = ""
    try:
        doc = docx.Document(path)
        for para in doc.paragraphs:
            text += para.text + "\n"
    except Exception as e:
        print(f"Error reading DOCX {path}: {e}")
    return text

def load_resume(path):
    """Detects file type and loads resume text."""
    if path.lower().endswith(".pdf"):
        return read_pdf(path)
    elif path.lower().endswith(".docx"):
        return read_docx(path)
    else:
        return ""

# --- Embedding helper ---
def embed_text(text):
    """Generates an embedding for given text using the Azure OpenAI embedding model."""
    try:
        response = client.embeddings.create(
            model=EMBED_MODEL,
            input=text[:8000]  # trim to avoid exceeding token limits
        )
        return response.data[0].embedding
    except Exception as e:
        print(f"Error creating embedding: {e}")
        return None

# --- Resume Standardization function ---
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
        "Here is the raw resume text to standardize:\n\n"
        f"'{raw_resume_text}'"
    )

    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {"role": "system", "content": "You are a helpful assistant that outputs only JSON."},
                {"role": "user", "content": prompt}
            ],
            # Removed temperature=0.0 to comply with model constraints
        )
        
        standardized_json_str = response.choices[0].message.content.strip()
        standardized_data = json.loads(standardized_json_str)
        return standardized_data

    except json.JSONDecodeError as e:
        print(f"Error decoding JSON response from model: {e}")
        print(f"Model's raw response was: {standardized_json_str}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred during standardization: {e}")
        return None

# --- Screening pipeline ---
def screen_resumes(job_desc_file, resumes_folder):
    """
    Screens resumes against a job description using embeddings and cosine similarity.
    """
    # 1. Load job description
    try:
        with open(job_desc_file, "r", encoding="utf-8") as f:
            jd_text = f.read()
    except FileNotFoundError:
        print(f"Error: Job description file '{job_desc_file}' not found.")
        return pd.DataFrame()

    jd_vec = embed_text(jd_text)
    if jd_vec is None:
        print("Failed to embed job description. Exiting.")
        return pd.DataFrame()

    # 2. Load resumes and store their text
    resumes_data = []
    for fname in os.listdir(resumes_folder):
        fpath = os.path.join(resumes_folder, fname)
        text = load_resume(fpath)
        if not text.strip():
            print(f"Skipping empty or unreadable file: {fname}")
            continue
        resumes_data.append({"filename": fname, "text": text})
    
    if not resumes_data:
        print("No resumes found in the 'resumes' folder. Please add some files.")
        return pd.DataFrame()

    # 3. Embed all resume texts
    all_embeddings = [embed_text(d['text']) for d in resumes_data]
    # Filter out any failed embeddings
    valid_embeddings_and_data = [(emb, data) for emb, data in zip(all_embeddings, resumes_data) if emb is not None]
    
    if not valid_embeddings_and_data:
        print("No valid embeddings could be generated from the resumes. Exiting.")
        return pd.DataFrame()

    valid_embeddings = [item[0] for item in valid_embeddings_and_data]
    valid_resumes_data = [item[1] for item in valid_embeddings_and_data]

    # 4. Compute similarity
    jd_vec_2d = np.array([jd_vec])
    similarity_scores = cosine_similarity(jd_vec_2d, valid_embeddings)[0]
    
    # Add scores to the data list
    for i, score in enumerate(similarity_scores):
        valid_resumes_data[i]["similarity"] = score
        
    # 5. Sort by similarity
    df = pd.DataFrame(valid_resumes_data).sort_values("similarity", ascending=False)
    return df

if __name__ == "__main__":
    RESUMES_DIR = "resumes"
    if not os.path.exists(RESUMES_DIR):
        print(f"Creating '{RESUMES_DIR}' directory. Please add resumes here.")
        os.makedirs(RESUMES_DIR)
        sys.exit(0)

    # --- Screening part ---
    df = screen_resumes("job_description.txt", RESUMES_DIR)
    
    if not df.empty:
        print("\n--- Top matching resumes ---")
        print(df[['filename', 'similarity']].head(5))

        # --- Standardization part for the top 3 ---
        print("\n--- Standardizing Top 3 Resumes ---")
        top_resumes = df.head(3)
        
        for index, row in top_resumes.iterrows():
            filename = row['filename']
            raw_text = row['text']
            
            print(f"\nProcessing {filename}...")
            standardized_resume_data = standardize_resume(raw_text)
            
            if standardized_resume_data:
                print(f"✅ Standardization complete for {filename}.")
                # Save the JSON to a file
                output_filename = f"standardized_{filename.replace('.pdf', '').replace('.docx', '')}.json"
                with open(os.path.join(os.getcwd(), output_filename), "w", encoding="utf-8") as f:
                    json.dump(standardized_resume_data, f, indent=2)
                print(f"   Saved to: {output_filename}")
            else:
                print(f"❌ Failed to standardize {filename}.")