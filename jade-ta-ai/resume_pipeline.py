import os, sys
from dotenv import load_dotenv
from openai import AzureOpenAI
from azure.ai.formrecognizer import DocumentAnalysisClient
from azure.core.credentials import AzureKeyCredential

# Load environment variables
load_dotenv()

# --- Azure OpenAI client ---
client = AzureOpenAI(
    api_key=os.getenv("AZURE_OPENAI_API_KEY"),
    azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
    api_version=os.getenv("AZURE_OPENAI_API_VERSION")
)

CHAT_DEPLOYMENT = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT")
EMBED_DEPLOYMENT = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")

# --- Azure Document Intelligence client ---
docintel_endpoint = os.getenv("AZURE_DOC_INTELLIGENCE_ENDPOINT")
docintel_key = os.getenv("AZURE_DOC_INTELLIGENCE_KEY")

doc_client = None
if docintel_endpoint and docintel_key:
    doc_client = DocumentAnalysisClient(
        endpoint=docintel_endpoint,
        credential=AzureKeyCredential(docintel_key)
    )

def parse_resume(path):
    """Extract text from a resume PDF using Document Intelligence."""
    if not doc_client:
        raise RuntimeError("Document Intelligence is not configured. Please add keys in .env")

    with open(path, "rb") as f:
        poller = doc_client.begin_analyze_document("prebuilt-document", document=f)
        result = poller.result()
    text = " ".join([p.content for p in result.paragraphs])
    return text

def create_embedding(text):
    """Generate embedding for given text using Azure OpenAI."""
    response = client.embeddings.create(
        model=EMBED_DEPLOYMENT,
        input=text[:8000]  # limit input size
    )
    return response.data[0].embedding

def test_chat(prompt: str):
    """Test Chat model with a prompt."""
    response = client.chat.completions.create(
        model=CHAT_DEPLOYMENT,
        messages=[
            {"role": "system", "content": "You are a helpful AI assistant."},
            {"role": "user", "content": prompt}
        ]
    )
    return response.choices[0].message.content

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python resume_pipeline.py <resume.pdf>")
        print("  python resume_pipeline.py test-chat")
        sys.exit(1)

    if sys.argv[1] == "test-chat":
        print("Testing Chat Model...")
        reply = test_chat("Write a 2 line summary about AI in hiring.")
        print("Chat Model Reply:\n", reply)
    else:
        file_path = sys.argv[1]
        print(f"Parsing {file_path}...")

        text = parse_resume(file_path)
        print("\nExtracted text (first 500 chars):")
        print(text[:500])

        emb = create_embedding(text)
        print("\nEmbedding created. Vector length:", len(emb))
