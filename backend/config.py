import os
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GOOGLE_FACT_CHECK_API_KEY = os.environ.get("GOOGLE_FACT_CHECK_API_KEY", "")
GEMINI_EMBEDDING_MODEL = os.environ.get("GEMINI_EMBEDDING_MODEL", "text-embedding-004")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

API_CORS_ORIGINS = tuple(
    origin.strip()
    for origin in os.environ.get(
        "API_CORS_ORIGINS", "http://127.0.0.1:5000,http://localhost:5000"
    ).split(",")
    if origin.strip()
)
SEED_DEMO_DATA = os.environ.get("SEED_DEMO_DATA", "false").lower() in {"1", "true", "yes"}
MAX_TEXT_LENGTH = int(os.environ.get("MAX_TEXT_LENGTH", "10000"))
MAX_IMAGE_BYTES = int(os.environ.get("MAX_IMAGE_BYTES", str(5 * 1024 * 1024)))
MAX_FEED_LIMIT = int(os.environ.get("MAX_FEED_LIMIT", "100"))
MAX_EXPORT_ROWS = int(os.environ.get("MAX_EXPORT_ROWS", "10000"))

# Veracity engine weights
W_BIAS = 0.3
W_DOMAIN = 0.3
W_EVIDENCE = 0.4
