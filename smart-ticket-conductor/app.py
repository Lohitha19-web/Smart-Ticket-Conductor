from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import os
import qrcode
from io import BytesIO
import base64
from datetime import datetime
import uuid

app = Flask(__name__)
app.config['SECRET_KEY'] = 'smartticketconductor'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///tickets.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'static/uploads'

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)

# Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(15), nullable=False)
    email = db.Column(db.String(100), nullable=True)
    aadhar_number = db.Column(db.String(12), nullable=False, unique=True)
    aadhar_photo = db.Column(db.String(255), nullable=False)
    user_photo = db.Column(db.String(255), nullable=False)
    ticket_id = db.Column(db.String(36), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    vehicle_number = db.Column(db.String(20), nullable=False, unique=True)
    start_location = db.Column(db.String(100), nullable=False)
    end_location = db.Column(db.String(100), nullable=False)
    password = db.Column(db.String(255), nullable=False)

class Entry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin.id'), nullable=False)
    entry_time = db.Column(db.DateTime, default=datetime.utcnow)

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        phone = request.form['phone']
        email = request.form.get('email', '')  # Optional
        aadhar_number = request.form['aadhar_number']
        
        # Check if user already exists
        existing_user = User.query.filter_by(aadhar_number=aadhar_number).first()
        if existing_user:
            flash('User with this Aadhar number already exists')
            return redirect(url_for('register'))
        
        # Handle file uploads
        aadhar_photo = request.files['aadhar_photo']
        user_photo = request.files['user_photo']
        
        if not aadhar_photo or not user_photo:
            flash('Both Aadhar photo and user photo are required')
            return redirect(url_for('register'))
        
        # Save files
        aadhar_filename = secure_filename(f"aadhar_{aadhar_number}_{uuid.uuid4()}.jpg")
        user_filename = secure_filename(f"user_{aadhar_number}_{uuid.uuid4()}.jpg")
        
        aadhar_photo.save(os.path.join(app.config['UPLOAD_FOLDER'], aadhar_filename))
        user_photo.save(os.path.join(app.config['UPLOAD_FOLDER'], user_filename))
        
        # Generate ticket ID
        ticket_id = str(uuid.uuid4())
        
        # Create new user
        new_user = User(
            name=name,
            phone=phone,
            email=email,
            aadhar_number=aadhar_number,
            aadhar_photo=aadhar_filename,
            user_photo=user_filename,
            ticket_id=ticket_id
        )
        
        db.session.add(new_user)
        db.session.commit()
        
        # Redirect to ticket page
        return redirect(url_for('ticket', ticket_id=ticket_id))
    
    return render_template('register.html')

@app.route('/ticket/<ticket_id>')
def ticket(ticket_id):
    user = User.query.filter_by(ticket_id=ticket_id).first_or_404()
    
    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(ticket_id)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    buffered = BytesIO()
    img.save(buffered)
    qr_img = base64.b64encode(buffered.getvalue()).decode('utf-8')
    
    return render_template('ticket.html', user=user, qr_img=qr_img)

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        vehicle_number = request.form['vehicle_number']
        start_location = request.form['start_location']
        end_location = request.form['end_location']
        password = request.form['password']
        
        admin = Admin.query.filter_by(vehicle_number=vehicle_number).first()
        
        if not admin:
            # First-time login, create admin
            hashed_password = generate_password_hash(password)
            new_admin = Admin(
                vehicle_number=vehicle_number,
                start_location=start_location,
                end_location=end_location,
                password=hashed_password
            )
            db.session.add(new_admin)
            db.session.commit()
            session['admin_id'] = new_admin.id
            flash('Admin account created successfully')
            return redirect(url_for('admin_dashboard'))
        
        # Existing admin, check password
        if check_password_hash(admin.password, password):
            session['admin_id'] = admin.id
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials')
    
    return render_template('admin_login.html')

@app.route('/admin/dashboard')
def admin_dashboard():
    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))
    
    admin_id = session['admin_id']
    admin = Admin.query.get_or_404(admin_id)
    
    # Count entries for this admin
    entry_count = Entry.query.filter_by(admin_id=admin_id).count()
    
    return render_template('admin_dashboard.html', admin=admin, entry_count=entry_count)

@app.route('/admin/scan')
def admin_scan():
    if 'admin_id' not in session:
        return redirect(url_for('admin_login'))
    
    return render_template('scan.html')

@app.route('/api/verify-ticket', methods=['POST'])
def verify_ticket():
    if 'admin_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401
    
    data = request.json
    ticket_id = data.get('ticket_id')
    
    user = User.query.filter_by(ticket_id=ticket_id).first()
    
    if not user:
        return jsonify({'success': False, 'message': 'Invalid ticket'}), 404
    
    # Record entry
    new_entry = Entry(
        user_id=user.id,
        admin_id=session['admin_id']
    )
    db.session.add(new_entry)
    db.session.commit()
    
    return jsonify({
        'success': True, 
        'message': 'Ticket verified',
        'user': {
            'name': user.name,
            'phone': user.phone,
            'aadhar_number': user.aadhar_number,
            'photo_url': url_for('static', filename=f'uploads/{user.user_photo}')
        }
    })

@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_id', None)
    return redirect(url_for('index'))

@app.route('/api/entry-count')
def entry_count():
    if 'admin_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401
    
    admin_id = session['admin_id']
    count = Entry.query.filter_by(admin_id=admin_id).count()
    
    return jsonify({'success': True, 'count': count})

# Create database tables
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)

