import os
import pymysql
import requests
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles 
from starlette.responses import FileResponse
from azure.storage.blob import BlobServiceClient

app = FastAPI()

# Mount static files (Ensure you have a 'static' folder with index.html in the same directory)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
async def serve_frontend():
    return FileResponse("static/index.html")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- CONFIGURATION (Injected by Azure) ---
# We get these from the Environment Variables set in the script
DB_HOST = os.getenv("DB_HOST")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
STORAGE_CONN_STR = f"DefaultEndpointsProtocol=https;AccountName={os.getenv('AZURE_STORAGE_ACCOUNT')};AccountKey={os.getenv('AZURE_STORAGE_KEY')};EndpointSuffix=core.windows.net"
# You will get this URL after deploying the Azure Function (Part 3)
ML_API_URL = os.getenv("ML_API_URL", "http://localhost:7071/api/score_resume") 

# --- 1. AZURE SQL DATABASE CONNECTION ---
def get_db_connection():
    # SSL is required for Azure MySQL by default. 
    # For a student project, you can disable "Require Secure Transport" in Azure Portal -> Server Parameters
    # OR allow insecure connections here for simplicity if the server allows it.
    return pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASS,
        database=DB_NAME,
        cursorclass=pymysql.cursors.DictCursor,
        ssl={'fake_flag_to_enable_ssl': True} # Azure requires SSL handshake
    )

# Initialize DB Table (Run once on startup)
def init_db():
    try:
        conn = get_db_connection()
        with conn.cursor() as cursor:
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS scores (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    filename VARCHAR(255),
                    candidate_name VARCHAR(255),
                    score INT,
                    comments TEXT
                )
            ''')
        conn.commit()
        conn.close()
        print("Database initialized successfully.")
    except Exception as e:
        print(f"DB Error: {e}")

# Run DB init on app startup
init_db()

# --- API ENDPOINTS ---

@app.post("/upload_resume/")
async def upload_resume(file: UploadFile = File(...), candidate_name: str = Form(...)):
    filename = file.filename
    
    # 1. Save to Azure Blob Storage
    try:
        blob_service_client = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
        container_client = blob_service_client.get_container_client("resumes")
        blob_client = container_client.get_blob_client(filename)
        
        # Read file content
        file_content = await file.read()
        blob_client.upload_blob(file_content, overwrite=True)
        storage_url = blob_client.url
    except Exception as e:
        return {"status": "error", "message": f"Blob Upload Failed: {str(e)}"}

    # 2. Extract Text (Simplified for demo)
    try:
        resume_text = file_content.decode("utf-8")
    except:
        resume_text = "python cloud azure" # Fallback for binary files

    # 3. Call External AI Model (The 2nd Compute Type)
    # We send the text to the Azure Function
    try:
        response = requests.post(ML_API_URL, json={"text": resume_text})
        if response.status_code == 200:
            ai_data = response.json()
            score = ai_data.get("score", 0)
            reason = ai_data.get("reason", "No analysis")
        else:
            score = 50
            reason = "AI Service Unavailable"
    except Exception as e:
        score = 0
        reason = f"AI Connection Failed: {str(e)}"

    # 4. Save to Azure MySQL
    try:
        conn = get_db_connection()
        with conn.cursor() as cursor:
            sql = "INSERT INTO scores (filename, candidate_name, score, comments) VALUES (%s, %s, %s, %s)"
            cursor.execute(sql, (filename, candidate_name, score, reason))
        conn.commit()
        conn.close()
    except Exception as e:
        return {"status": "error", "message": f"Database Save Failed: {str(e)}"}

    return {
        "status": "success",
        "candidate": candidate_name,
        "ai_score": score,
        "ai_analysis": reason,
        "storage_location": storage_url
    }

@app.get("/get_dashboard")
def get_dashboard():
    try:
        conn = get_db_connection()
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM scores ORDER BY id DESC")
            rows = cursor.fetchall()
        conn.close()
        return rows
    except Exception as e:
        return {"error": str(e)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=80)