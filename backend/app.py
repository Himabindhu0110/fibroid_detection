import os
import uuid
import datetime
import hashlib
import bcrypt
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
import io
from main import run_pipeline

app = Flask(__name__)
app.config['SECRET_KEY'] = 'fibrovision-ai-secret-key'
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'db.sqlite3')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False

CORS(
    app,
    supports_credentials=True,
    origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5000",
        "http://localhost:5000",
    ],
)
db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

def ist_now():
    return datetime.datetime.now(IST)


def to_ist(dt_value):
    if dt_value is None:
        return None
    # Keep IST timestamps stable in output.
    # For SQLite/legacy naive datetimes, treat values as IST local time
    # to avoid adding an extra +5:30 shift on display.
    if dt_value.tzinfo is None:
        dt_value = dt_value.replace(tzinfo=IST)
    return dt_value.astimezone(IST)

def record_to_result(record):
    result = {
        "record_id": record.id,
        "status": record.status,
        "confidence": record.confidence,
        "length_cm": record.length_cm,
        "width_cm": record.width_cm,
        "area_cm2": record.area_cm2,
        "grade": record.grade,
        "figo": record.figo,
    }
    if record.result_image:
        result["bbox_url"] = f"/record/image/{record.id}"
    else:
        # Keep image preview working for "no fibroid" rows too
        result["bbox_url"] = f"/record/image/{record.id}"
    if record.pdf_report:
        result["pdf_url"] = f"/record/report/{record.id}"
    return result

# Folders for temporary storage before DB persistence
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "user_uploads")
RESULTS_FOLDER = os.path.join(os.path.dirname(__file__), "results")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULTS_FOLDER, exist_ok=True)
TEMP_ANALYSES = {}

# Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    full_name = db.Column(db.String(100))
    age = db.Column(db.Integer)
    gender = db.Column(db.String(20))
    blood_group = db.Column(db.String(10))
    created_at = db.Column(db.DateTime(timezone=True), default=ist_now)
    records = db.relationship('AnalysisRecord', backref='user', lazy=True)

class AnalysisRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    upload_date = db.Column(db.DateTime(timezone=True), default=ist_now)
    status = db.Column(db.String(50))
    confidence = db.Column(db.Float)
    length_cm = db.Column(db.Float)
    width_cm = db.Column(db.Float)
    area_cm2 = db.Column(db.Float)
    grade = db.Column(db.String(50))
    figo = db.Column(db.String(50))

    # Blobs
    original_image = db.Column(db.LargeBinary)
    result_image = db.Column(db.LargeBinary)
    pdf_report = db.Column(db.LargeBinary)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Auth Routes
@app.route("/signup", methods=["POST"])
def signup():
    data = request.json
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username already exists"}), 400
    
    hashed_password = bcrypt.hashpw(data['password'].encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    new_user = User(
        username=data['username'],
        email=data['email'],
        password_hash=hashed_password,
        full_name=data.get('full_name', ''),
        age=data.get('age'),
        gender=data.get('gender'),
        blood_group=data.get('blood_group')
    )
    db.session.add(new_user)
    db.session.commit()
    return jsonify({"message": "User created successfully"}), 201

@app.route("/login", methods=["POST"])
def login():
    data = request.json
    user = User.query.filter_by(username=data['username']).first()
    if user and bcrypt.checkpw(data['password'].encode('utf-8'), user.password_hash.encode('utf-8')):
        login_user(user)
        return jsonify({
            "message": "Login successful",
            "user": {
                "username": user.username,
                "full_name": user.full_name,
                "email": user.email
            }
        })
    return jsonify({"error": "Invalid username or password"}), 401

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return jsonify({"message": "Logged out successfully"})

@app.route("/user_info")
def user_info():
    if current_user.is_authenticated:
        return jsonify({
            "authenticated": True,
            "user": {
                "username": current_user.username,
                "full_name": current_user.full_name,
                "email": current_user.email,
                "age": current_user.age,
                "gender": current_user.gender,
                "blood_group": current_user.blood_group
            }
        })
    return jsonify({"authenticated": False})

@app.route("/profile")
@login_required
def profile():
    records = AnalysisRecord.query.filter_by(user_id=current_user.id).order_by(AnalysisRecord.upload_date.desc()).all()
    history = []
    for r in records:
        upload_date_ist = to_ist(r.upload_date)
        history.append({
            "id": r.id,
            "filename": r.filename,
            "date": upload_date_ist.strftime("%Y-%m-%d %H:%M IST") if upload_date_ist else "",
            "status": r.status,
            "confidence": r.confidence,
            "length_cm": r.length_cm,
            "width_cm": r.width_cm,
            "area_cm2": r.area_cm2,
            "grade": r.grade,
            "figo": r.figo
        })
    created_at_ist = to_ist(current_user.created_at)
    return jsonify({
        "user": {
            "username": current_user.username,
            "full_name": current_user.full_name,
            "email": current_user.email,
            "age": current_user.age,
            "gender": current_user.gender,
            "blood_group": current_user.blood_group,
            "created_at": created_at_ist.strftime("%Y-%m-%d") if created_at_ist else ""
        },
        "history": history
    })

# Analysis Routes
@app.route("/analyze", methods=["POST"])
@login_required
def analyze():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["file"]
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    # Read original file for storage
    original_data = file.read()
    file.seek(0) # Reset pointer for saving to disk temporarily

    force_reanalyze = request.args.get("force") == "1"
    image_hash = hashlib.sha256(original_data).hexdigest()

    # Fast path for repeated testing: reuse computed outputs for identical images,
    if not force_reanalyze:
        recent_records = (
            AnalysisRecord.query
            .filter_by(user_id=current_user.id)
            .order_by(AnalysisRecord.upload_date.desc())
            .limit(100)
            .all()
        )
        for rec in recent_records:
            if rec.original_image and hashlib.sha256(rec.original_image).hexdigest() == image_hash:
                analysis_token = str(uuid.uuid4())
                TEMP_ANALYSES[analysis_token] = {
                    "user_id": current_user.id,
                    "filename": file.filename,
                    "status": rec.status,
                    "confidence": rec.confidence,
                    "length_cm": rec.length_cm,
                    "width_cm": rec.width_cm,
                    "area_cm2": rec.area_cm2,
                    "grade": rec.grade,
                    "figo": rec.figo,
                    "original_image": rec.original_image,
                    "result_image": rec.result_image,
                    "pdf_report": rec.pdf_report,
                }
                response = {
                    "analysis_token": analysis_token,
                    "status": rec.status,
                    "confidence": rec.confidence,
                    "length_cm": rec.length_cm,
                    "width_cm": rec.width_cm,
                    "area_cm2": rec.area_cm2,
                    "grade": rec.grade,
                    "figo": rec.figo,
                    "already_saved": False,
                    "bbox_url": f"/temp/image/{analysis_token}",
                }
                if rec.pdf_report:
                    response["pdf_url"] = f"/temp/report/{analysis_token}"
                return jsonify(response)

    unique_filename = str(uuid.uuid4()) + "_" + file.filename
    temp_path = os.path.join(UPLOAD_FOLDER, unique_filename)
    file.save(temp_path)

    try:
        # Run prediction pipeline
        result = run_pipeline(temp_path, unique_filename)
        
        # Load generated files into blobs
        bbox_data = None
        pdf_data = None
        
        if "bbox_url" in result:
            bbox_filename = result['bbox_url'].split('/')[-1]
            bbox_path = os.path.join(RESULTS_FOLDER, bbox_filename)
            if os.path.exists(bbox_path):
                with open(bbox_path, "rb") as f:
                    bbox_data = f.read()
                os.remove(bbox_path) # Clean up
        
        if "pdf_url" in result:
            pdf_filename = result['pdf_url'].split('/')[-1]
            pdf_path = os.path.join(RESULTS_FOLDER, pdf_filename)
            if os.path.exists(pdf_path):
                with open(pdf_path, "rb") as f:
                    pdf_data = f.read()
                os.remove(pdf_path) # Clean up

        # Keep analysis temporary until user explicitly saves to profile.
        analysis_token = str(uuid.uuid4())
        TEMP_ANALYSES[analysis_token] = {
            "user_id": current_user.id,
            "filename": file.filename,
            "status": result.get('status'),
            "confidence": result.get('confidence'),
            "length_cm": result.get('length_cm'),
            "width_cm": result.get('width_cm'),
            "area_cm2": result.get('area_cm2'),
            "grade": result.get('grade'),
            "figo": result.get('figo'),
            "original_image": original_data,
            "result_image": bbox_data,
            "pdf_report": pdf_data,
        }

        response = {
            "analysis_token": analysis_token,
            "status": result.get('status'),
            "confidence": result.get('confidence'),
            "length_cm": result.get('length_cm'),
            "width_cm": result.get('width_cm'),
            "area_cm2": result.get('area_cm2'),
            "grade": result.get('grade'),
            "figo": result.get('figo'),
            "already_saved": False,
            "bbox_url": f"/temp/image/{analysis_token}",
        }
        if pdf_data:
            response["pdf_url"] = f"/temp/report/{analysis_token}"

        return jsonify(response)

    finally:
        # Clean up temp upload file
        if os.path.exists(temp_path):
            os.remove(temp_path)

@app.route("/analysis/save", methods=["POST"])
@login_required
def save_analysis():
    data = request.json or {}
    token = data.get("analysis_token")
    if not token:
        return jsonify({"error": "analysis_token is required"}), 400

    temp = TEMP_ANALYSES.get(token)
    if not temp:
        return jsonify({"error": "Analysis not found or expired"}), 404
    if temp.get("user_id") != current_user.id:
        return jsonify({"error": "Unauthorized"}), 403

    record = AnalysisRecord(
        user_id=current_user.id,
        filename=temp.get("filename") or "uploaded_scan",
        status=temp.get("status"),
        confidence=temp.get("confidence"),
        length_cm=temp.get("length_cm"),
        width_cm=temp.get("width_cm"),
        area_cm2=temp.get("area_cm2"),
        grade=temp.get("grade"),
        figo=temp.get("figo"),
        original_image=temp.get("original_image"),
        result_image=temp.get("result_image"),
        pdf_report=temp.get("pdf_report"),
    )
    db.session.add(record)
    db.session.commit()

    # Remove token once persisted.
    TEMP_ANALYSES.pop(token, None)

    return jsonify(record_to_result(record))

# Data serving routes
@app.route("/record/image/<int:record_id>")
@login_required
def get_db_image(record_id):
    record = AnalysisRecord.query.get_or_404(record_id)
    if record.user_id != current_user.id:
        return jsonify({"error": "Unauthorized"}), 403
    
    if record.result_image:
        return send_file(io.BytesIO(record.result_image), mimetype='image/jpeg')
    return send_file(io.BytesIO(record.original_image), mimetype='image/jpeg')

@app.route("/record/report/<int:record_id>")
@login_required
def get_db_report(record_id):
    record = AnalysisRecord.query.get_or_404(record_id)
    if record.user_id != current_user.id:
        return jsonify({"error": "Unauthorized"}), 403
    if record.pdf_report:
        return send_file(
            io.BytesIO(record.pdf_report),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"report_{record.filename}.pdf"
        )
    return jsonify({"error": "Report not found"}), 404

@app.route("/temp/image/<analysis_token>")
@login_required
def get_temp_image(analysis_token):
    temp = TEMP_ANALYSES.get(analysis_token)
    if not temp:
        return jsonify({"error": "Analysis not found or expired"}), 404
    if temp.get("user_id") != current_user.id:
        return jsonify({"error": "Unauthorized"}), 403

    if temp.get("result_image"):
        return send_file(io.BytesIO(temp["result_image"]), mimetype='image/jpeg')
    if temp.get("original_image"):
        return send_file(io.BytesIO(temp["original_image"]), mimetype='image/jpeg')
    return jsonify({"error": "Image not found"}), 404


@app.route("/temp/report/<analysis_token>")
@login_required
def get_temp_report(analysis_token):
    temp = TEMP_ANALYSES.get(analysis_token)
    if not temp:
        return jsonify({"error": "Analysis not found or expired"}), 404
    if temp.get("user_id") != current_user.id:
        return jsonify({"error": "Unauthorized"}), 403

    if temp.get("pdf_report"):
        return send_file(
            io.BytesIO(temp["pdf_report"]),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"report_{temp.get('filename', 'scan')}.pdf"
        )
    return jsonify({"error": "Report not found"}), 404


# Backward compatibility / legacy routes
@app.route("/report/<filename>")
def download_report(filename):
    return jsonify({"error": "Use /record/report/<id> or /temp/report/<analysis_token>"}), 410

@app.route("/result_image/<filename>")
def get_result_image(filename):
    return jsonify({"error": "Files are now stored in database. Please access via profile."}), 410

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5000)