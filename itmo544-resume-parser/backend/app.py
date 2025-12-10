cat > backend/app.py <<'PY'
import os, json, logging
from flask import Flask, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from resume_parser import parse_resume
from flask_cors import CORS
import boto3

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("resume-backend")

app = Flask(__name__, static_folder='../frontend', static_url_path='/')
CORS(app)  # allow cross-origin requests for separated frontend

S3_BUCKET = os.environ.get("RESUME_BUCKET_NAME")
if not S3_BUCKET:
    logger.error("RESUME_BUCKET_NAME environment variable not set. Exiting.")
    raise SystemExit("RESUME_BUCKET_NAME environment variable not set")

s3_client = boto3.client('s3')

ALLOWED_EXT = {'.pdf', '.docx', '.doc'}

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status':'ok'}), 200

@app.route('/upload', methods=['POST'])
def upload_resume():
    if 'file' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file part'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'status': 'error', 'message': 'No selected file'}), 400

    filename = secure_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        return jsonify({'status': 'error', 'message': f'Unsupported file type: {ext}'}), 400

    file_path = f"/tmp/{filename}"
    try:
        file.save(file_path)
        logger.info("Saved uploaded file to %s", file_path)

        try:
            parsed_data = parse_resume(file_path)
        except Exception as e:
            logger.exception("Parsing failed")
            return jsonify({'status': 'error', 'message': 'Parsing failed', 'detail': str(e)}), 500

        body = json.dumps(parsed_data)
        s3_key = f"resumes/{os.path.splitext(filename)[0]}.json"
        s3_client.put_object(Bucket=S3_BUCKET, Key=s3_key, Body=body, ContentType='application/json')
        logger.info("Saved parsed resume to s3://%s/%s", S3_BUCKET, s3_key)
        return jsonify({'status': 'success', 's3_key': s3_key}), 200
    finally:
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                logger.info("Removed temp file %s", file_path)
        except Exception:
            logger.exception("Failed to remove temp file")

# If backend hosts frontend (not used when strictly separate)
@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')
PY
