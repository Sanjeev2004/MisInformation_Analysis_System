# Netlify deployment note

The application is a Python FastAPI/Flask service and cannot run as a static Netlify site without an adapter. Deploy the backend and Flask frontend to a Python-capable service, then use Netlify as the public edge only if you add a proxy or Netlify Function adapter.

Set the production frontend's `BACKEND_URL` to the deployed FastAPI URL and configure `API_CORS_ORIGINS` on the backend to the Netlify site URL.
