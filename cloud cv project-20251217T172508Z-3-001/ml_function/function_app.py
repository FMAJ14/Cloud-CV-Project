import azure.functions as func
import logging
import json

app = func.FunctionApp()

@app.route(route="score_resume", auth_level=func.AuthLevel.ANONYMOUS)
def score_resume(req: func.HttpRequest) -> func.HttpResponse:
    logging.info('Processing resume scoring request.')

    try:
        req_body = req.get_json()
        resume_text = req_body.get('text', '').lower()
    except ValueError:
        return func.HttpResponse("Invalid JSON", status_code=400)

    # Scoring Logic
    base_score = 50
    keywords = ['python', 'java', 'cloud', 'azure', 'ai', 'sql', 'fastapi', 'docker']
    found_keywords = [word for word in keywords if word in resume_text]
    
    score = base_score + (len(found_keywords) * 10)
    final_score = min(score, 99)
    
    response_data = {
        "score": final_score,
        "reason": f"Detected skills: {', '.join(found_keywords)}"
    }

    return func.HttpResponse(
        json.dumps(response_data),
        mimetype="application/json",
        status_code=200
    )