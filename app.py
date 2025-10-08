# --- Vendor Product Management ---
from werkzeug.utils import secure_filename
import os
import os
import sqlite3
from flask import Flask, request, redirect, url_for, session, flash, send_from_directory, render_template, jsonify
from authlib.integrations.flask_client import OAuth
from functools import wraps
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf.csrf import CSRFProtect
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import secrets
import time
from datetime import datetime, timedelta
import re
import logging
import math
import json
import requests
import random
import uuid

# Load environment variables from .env file
def load_env_file():
    """Load environment variables from .env file if it exists"""
    if os.path.exists('.env'):
        with open('.env', 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    os.environ[key] = value

# Load .env on startup
load_env_file()

# Configure security logging
security_logger = logging.getLogger('security')
security_handler = logging.FileHandler('security.log')
security_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(levelname)s - %(message)s'
))
security_logger.addHandler(security_handler)
security_logger.setLevel(logging.WARNING)

# Flask app setup (must be before any use of app)
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'your_secret_key_here_change_in_production')
app.config['UPLOAD_FOLDER'] = 'static/images'
app.config['DATABASE'] = 'ecommerce.db'
app.config['WTF_CSRF_ENABLED'] = False  # Disabled for academic/demo purposes
app.config['SESSION_COOKIE_SECURE'] = False  # Allow cookies over HTTP in Replit development
app.config['SESSION_COOKIE_HTTPONLY'] = True  # Prevent JavaScript access to cookies
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # CSRF protection

# Payment configuration
app.config['HDEV_API_ID'] = os.environ.get('HDEV_API_ID', 'your_hdev_api_id')
app.config['HDEV_API_KEY'] = os.environ.get('HDEV_API_KEY', 'your_hdev_api_key')


# Login decorator and user role helper functions
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            flash('Please log in to access this page.', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def get_user_role():
    if 'user' in session:
        return session['user'].get('role', 'customer')
    return None

def safe_sql_execute(cursor, query, params=None):
    """Safe SQL execution with error handling and logging"""
    try:
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        return True
    except sqlite3.Error as e:
        security_logger.error(f"SQL Error: {e} - Query: {query}")
        return False

# Google OAuth setup
oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id='YOUR_GOOGLE_CLIENT_ID',
    client_secret='YOUR_GOOGLE_CLIENT_SECRET',
    access_token_url='https://accounts.google.com/o/oauth2/token',
    access_token_params=None,
    authorize_url='https://accounts.google.com/o/oauth2/auth',
    authorize_params=None,
    api_base_url='https://www.googleapis.com/oauth2/v1/',
    userinfo_endpoint='https://openidconnect.googleapis.com/v1/userinfo',
    client_kwargs={'scope': 'openid email profile'},
)

# Database helpers
def get_db():
    conn = sqlite3.connect(app.config['DATABASE'])
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # Check if users table exists - if it does, database is already initialized
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
    existing_db = c.fetchone()
    
    if existing_db:
        # Database exists, check for new payment columns and add them if missing
        c.execute("PRAGMA table_info(orders)")
        columns = [row[1] for row in c.fetchall()]
        
        if 'phone_number' not in columns:
            c.execute('ALTER TABLE orders ADD COLUMN phone_number TEXT')
        if 'delivery_address' not in columns:
            c.execute('ALTER TABLE orders ADD COLUMN delivery_address TEXT')
        if 'transaction_ref' not in columns:
            c.execute('ALTER TABLE orders ADD COLUMN transaction_ref TEXT')
        if 'payment_status' not in columns:
            c.execute('ALTER TABLE orders ADD COLUMN payment_status TEXT DEFAULT "Pending"')
        
        # Check for location columns in users table and add them if missing
        c.execute("PRAGMA table_info(users)")
        user_columns = [row[1] for row in c.fetchall()]
        
        if 'latitude' not in user_columns:
            c.execute('ALTER TABLE users ADD COLUMN latitude REAL')
        if 'longitude' not in user_columns:
            c.execute('ALTER TABLE users ADD COLUMN longitude REAL')
        if 'city' not in user_columns:
            c.execute('ALTER TABLE users ADD COLUMN city TEXT')
        if 'country' not in user_columns:
            c.execute('ALTER TABLE users ADD COLUMN country TEXT')
        
        # Add location fields to existing vendors (users with role='vendor')
        try:
            c.execute('''UPDATE users SET 
                         latitude = CASE 
                             WHEN role = 'vendor' AND latitude IS NULL THEN -1.9441 
                             ELSE latitude 
                         END,
                         longitude = CASE 
                             WHEN role = 'vendor' AND longitude IS NULL THEN 30.0619 
                             ELSE longitude 
                         END,
                         city = CASE 
                             WHEN role = 'vendor' AND city IS NULL THEN 'Kigali' 
                             ELSE city 
                         END,
                         country = CASE 
                             WHEN role = 'vendor' AND country IS NULL THEN 'Rwanda' 
                             ELSE country 
                         END
                         WHERE role = 'vendor' ''')
        except sqlite3.Error:
            pass  # Ignore if update fails
        
        # Create indexes for better performance
        try:
            c.execute('CREATE INDEX IF NOT EXISTS idx_transaction_ref ON orders(transaction_ref)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_user_location ON users(latitude, longitude)')
            c.execute('CREATE INDEX IF NOT EXISTS idx_user_city ON users(city, country)')
        except sqlite3.Error:
            pass  # Index might already exist
        
        conn.commit()
        conn.close()
        return

    # Create users table first (for foreign key reference)
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT,
        role TEXT DEFAULT 'customer',
        phone TEXT,
        address TEXT,
        latitude REAL,
        longitude REAL,
        city TEXT,
        country TEXT,
        is_active BOOLEAN DEFAULT 1,
        email_verified BOOLEAN DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_login TIMESTAMP,
        vendor_company TEXT,
        vendor_license TEXT
    )''')

    # Create products table with vendor_id
    c.execute('''CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        description TEXT,
        price REAL,
        category TEXT,
        stock INTEGER,
        image TEXT,
        vendor_id INTEGER,
        is_approved BOOLEAN DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(vendor_id) REFERENCES users(id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        product_id INTEGER,
        quantity INTEGER,
        total_price REAL,
        status TEXT DEFAULT 'Pending',
        phone_number TEXT,
        delivery_address TEXT,
        transaction_ref TEXT,
        payment_status TEXT DEFAULT 'Pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(product_id) REFERENCES products(id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        product_id INTEGER,
        rating INTEGER,
        comment TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(product_id) REFERENCES products(id)
    )''')

    # Create password reset tokens table
    c.execute('''CREATE TABLE IF NOT EXISTS password_reset_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        token TEXT UNIQUE,
        expires_at TIMESTAMP,
        used BOOLEAN DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')

    # Create failed login attempts table for rate limiting
    c.execute('''CREATE TABLE IF NOT EXISTS login_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT,
        ip_address TEXT,
        attempt_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        success BOOLEAN DEFAULT 0
    )''')

    # Create email verification tokens table
    c.execute('''CREATE TABLE IF NOT EXISTS email_verification_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        token TEXT UNIQUE,
        expires_at TIMESTAMP,
        used BOOLEAN DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')

    conn.commit()


    # No test accounts created (admin/manager/staff logic removed)
    conn.commit()


    # Ensure at least one super_admin exists (for academic/demo use)
    c.execute('SELECT id FROM users WHERE role = "super_admin" LIMIT 1')
    if not c.fetchone():
        from werkzeug.security import generate_password_hash
        c.execute('''INSERT INTO users (name, email, password, role, is_active, email_verified) VALUES (?, ?, ?, ?, ?, ?)''',
                  ("Example Super Admin", "superadmin@example.com", generate_password_hash("SuperAdmin123!"), "super_admin", 1, 1))
        conn.commit()

    # Get vendor ID for seeding products
    c.execute('SELECT id FROM users WHERE role = "vendor" LIMIT 1')
    vendor_result = c.fetchone()
    vendor_id = vendor_result['id'] if vendor_result else 1

    # Seed products with correct vendor_id
    products = [
        ('Fresh Meat Chicken', 'Premium quality meat chicken, farm-raised and healthy.', 15000, 'meat hens', 20, 'meat.jpg'),
        ('Live Poultry Hen', 'Healthy egg-laying hens, perfect for your farm.', 12000, 'poultry hens', 30, 'hen.jpg'),
        ('Fresh Farm Eggs', 'Organic farm-fresh eggs from free-range hens.', 5000, 'eggs', 100, 'eegs.jpg'),
        ('Organic Chicken Manure', 'Premium organic fertilizer from healthy chickens.', 8000, 'organic manure', 50, 'manure.png'),
    ]


@login_required
def change_role(user_id):
    if get_user_role() != 'super_admin':
        flash('Access denied: Super Admins only.', 'error')
        return redirect(url_for('index'))
    new_role = request.form.get('role')
    if new_role not in ['super_admin', 'vendor', 'customer']:
        flash('Invalid role.', 'error')
        return redirect(url_for('super_admin'))
    conn = get_db()
    c = conn.cursor()
    c.execute('UPDATE users SET role=? WHERE id=?', (new_role, user_id))
    conn.commit()
    conn.close()
    flash('User role updated.', 'success')
    return redirect(url_for('super_admin'))

# AI Recommendation System
def calculate_distance(lat1, lon1, lat2, lon2):
    """Calculate distance between two coordinates using Haversine formula"""
    if not all([lat1, lon1, lat2, lon2]):
        return float('inf')
    
    R = 6371  # Earth's radius in kilometers
    
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    
    return R * c

def get_openrouter_recommendation(user_data, vendor_data, product_data, user_preferences):
    """Get AI-powered recommendations using OpenRouter API"""
    api_key = os.environ.get('OPENROUTER_API_KEY')
    if not api_key:
        return None
    
    # Prepare data for AI analysis
    prompt = f"""
    You are an AI assistant for Smart Poultry, an e-commerce platform specializing in poultry products. 
    Analyze the following data and recommend the top 3 products for this customer based on:
    1. Their location and nearby vendors
    2. Their past purchase history and preferences
    3. Product ratings and popularity
    4. Vendor proximity and availability

    Customer Profile:
    - Location: {user_data.get('city', 'Unknown')}, {user_data.get('country', 'Unknown')}
    - Past purchases: {user_preferences.get('purchase_history', 'No previous purchases')}
    - Preferred categories: {user_preferences.get('preferred_categories', 'All categories')}

    Available Vendors and Products (sorted by proximity):
    {json.dumps(vendor_data, indent=2, default=str)}

    Product Details:
    {json.dumps(product_data, indent=2, default=str)}

    Please respond with a JSON object containing:
    {{
        "recommendations": [
            {{
                "product_id": <product_id>,
                "product_name": "<product_name>",
                "vendor_name": "<vendor_name>", 
                "reason": "<explanation for recommendation>",
                "distance_km": <distance_to_vendor>,
                "confidence_score": <0-100>
            }}
        ]
    }}

    Focus on recommending products from nearby vendors that match the customer's preferences and have good ratings.
    """

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://smartpoultry.replit.app",
        "X-Title": "Smart Poultry AI Recommendations"
    }

    data = {
        "model": "anthropic/claude-3.5-haiku",
        "messages": [
            {"role": "user", "content": prompt}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.7,
        "max_tokens": 1000
    }

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=data,
            timeout=30
        )
        print(f"DEBUG: OpenRouter API response status: {response.status_code}")
        print(f"DEBUG: OpenRouter API response text: {response.text}")
        if response.status_code == 200:
            result = response.json()
            content = result['choices'][0]['message']['content']
            print(f"DEBUG: OpenRouter API content: {content}")
            return json.loads(content)
        else:
            print(f"OpenRouter API error: {response.status_code} - {response.text}")
            return {'error': f'OpenRouter API error: {response.status_code}', 'details': response.text}
    except Exception as e:
        print(f"Error calling OpenRouter API: {e}")
        return {'error': 'Exception calling OpenRouter API', 'details': str(e)}

def get_nearby_vendors_and_products(user_lat, user_lon, max_distance=50):
    """Get vendors and their products within specified distance"""
    conn = get_db()
    c = conn.cursor()
    
    # Get all vendors with location data
    c.execute('''SELECT u.*, COUNT(p.id) as product_count 
                 FROM users u 
                 LEFT JOIN products p ON u.id = p.vendor_id 
                 WHERE u.role = 'vendor' AND u.is_active = 1 
                 AND u.latitude IS NOT NULL AND u.longitude IS NOT NULL
                 GROUP BY u.id''')
    vendors = c.fetchall()
    
    nearby_vendors = []
    for vendor in vendors:
        distance = calculate_distance(user_lat, user_lon, vendor['latitude'], vendor['longitude'])
        if distance <= max_distance:
            vendor_dict = dict(vendor)
            vendor_dict['distance_km'] = round(distance, 2)
            
            # Get vendor's products
            c.execute('''SELECT p.*, AVG(r.rating) as avg_rating, COUNT(r.id) as review_count
                         FROM products p 
                         LEFT JOIN reviews r ON p.id = r.product_id 
                         WHERE p.vendor_id = ? AND p.is_approved = 1 AND p.stock > 0
                         GROUP BY p.id''', (vendor['id'],))
            products = c.fetchall()
            vendor_dict['products'] = [dict(p) for p in products]
            nearby_vendors.append(vendor_dict)
    
    # Sort by distance
    nearby_vendors.sort(key=lambda x: x['distance_km'])
    conn.close()
    
    return nearby_vendors

def get_user_preferences(user_id):
    """Get user preferences based on purchase history"""
    conn = get_db()
    c = conn.cursor()
    
    # Get user's order history
    c.execute('''SELECT p.category, COUNT(*) as purchase_count, p.name, p.price
                 FROM orders o 
                 JOIN products p ON o.product_id = p.id 
                 WHERE o.user_id = ? AND o.status != 'Cancelled'
                 GROUP BY p.category, p.name, p.price
                 ORDER BY purchase_count DESC''', (user_id,))
    
    history = c.fetchall()
    
    # Calculate preferences
    preferences = {
        'purchase_history': [dict(h) for h in history[:10]],  # Last 10 purchases
        'preferred_categories': [],
        'avg_price_range': 0
    }
    
    if history:
        # Find most purchased categories
        category_counts = {}
        total_spent = 0
        total_items = 0
        
        for item in history:
            category = item['category']
            category_counts[category] = category_counts.get(category, 0) + item['purchase_count']
            total_spent += item['price'] * item['purchase_count']
            total_items += item['purchase_count']
        
        # Sort categories by frequency
        preferences['preferred_categories'] = sorted(
            category_counts.items(), 
            key=lambda x: x[1], 
            reverse=True
        )[:3]  # Top 3 categories
        
        preferences['avg_price_range'] = total_spent / total_items if total_items > 0 else 0
    
    conn.close()
    return preferences

# Utility functions
def validate_phone(phone):
    if not phone:
        return True  # Phone is optional
    pattern = r'^[\+]?[1-9][\d]{0,15}$'
    return re.match(pattern, phone.replace(' ', '').replace('-', '')) is not None

def sanitize_input(text):
    import html
    if text is None:
        return ""
    return html.escape(str(text).strip())

def validate_password_strength(password):
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"
    if not any(c.isupper() for c in password):
        return False, "Password must contain at least one uppercase letter"
    if not any(c.islower() for c in password):
        return False, "Password must contain at least one lowercase letter"
    if not any(c.isdigit() for c in password):
        return False, "Password must contain at least one number"
    special_chars = "!@#$%^&*()_+-=[]{}|;:,.<>?"
    if not any(c in special_chars for c in password):
        return False, "Password must contain at least one special character"
    return True, "Password is strong"

def generate_reset_token():
    return secrets.token_urlsafe(32)

def send_email(to_email, subject, body):
    try:
        msg = MIMEMultipart()
        msg['From'] = app.config['MAIL_USERNAME']
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'html'))
        server = smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT'])
        server.starttls()
        server.login(app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'])
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"Email sending failed: {e}")
        return False

def check_rate_limit(email, ip_address):
    conn = get_db()
    c = conn.cursor()
    cutoff_time = datetime.now() - timedelta(minutes=15)
    c.execute('''SELECT COUNT(*) FROM login_attempts \
                 WHERE (email=? OR ip_address=?) AND attempt_time > ? AND success=0''', \
              (email, ip_address, cutoff_time))
    failed_attempts = c.fetchone()[0]
    conn.close()
    return failed_attempts >= 5

def log_login_attempt(email, ip_address, success=False):
    conn = get_db()
    c = conn.cursor()
    c.execute('''INSERT INTO login_attempts (email, ip_address, success) \
                 VALUES (?, ?, ?)''', (email, ip_address, success))
    conn.commit()
    conn.close()
    if not success:
        security_logger.warning(f"Failed login attempt for {email} from {ip_address}")
    else:
        security_logger.info(f"Successful login for {email} from {ip_address}")

# HdevPayment import/restore (if still needed for payment)
try:
    from payment import HdevPayment
except ImportError:
    HdevPayment = None

# Routes
@app.route('/')
def index():
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT DISTINCT category FROM products')
    categories = [row['category'] for row in c.fetchall()]
    products = {}
    for cat in categories:
        c.execute('SELECT * FROM products WHERE category=?', (cat,))
        products[cat] = c.fetchall()

    # AI Recommendation for logged-in customers
    recommendations = None
    user_has_location = False
    if 'user' in session and session['user'].get('role') == 'customer':
        user_id = session['user']['user_id']
        # Get user data
        c.execute('SELECT * FROM users WHERE id=?', (user_id,))
        user_row = c.fetchone()
        user_data = dict(user_row) if user_row else {}
        
        # Check if user has location data
        user_has_location = user_data.get('latitude') is not None and user_data.get('longitude') is not None
        
        if user_has_location:
            # Get user preferences
            user_preferences = get_user_preferences(user_id)
            # Get nearby vendors and products
            user_lat = user_data.get('latitude')
            user_lon = user_data.get('longitude')
            vendor_data = get_nearby_vendors_and_products(user_lat, user_lon)
            # Get all products
            c.execute('SELECT * FROM products WHERE stock > 0 AND is_approved = 1')
            product_data = [dict(row) for row in c.fetchall()]
            # Get recommendations
            recommendations = get_openrouter_recommendation(user_data, vendor_data, product_data, user_preferences)
            
            # If API returns None (no API key), provide fallback recommendations
            if recommendations is None:
                # Get top rated products from nearby vendors as fallback
                if vendor_data:
                    fallback_products = []
                    for vendor in vendor_data[:3]:  # Top 3 closest vendors
                        if vendor.get('products'):
                            for product in vendor['products'][:2]:  # Top 2 products per vendor
                                fallback_products.append({
                                    'product_id': product['id'],
                                    'product_name': product['name'],
                                    'vendor_name': vendor.get('name', 'Unknown'),
                                    'reason': f"Popular product from a vendor {vendor['distance_km']:.1f}km away",
                                    'distance_km': vendor['distance_km'],
                                    'confidence_score': 75,
                                    'price': product['price'],
                                    'image': product['image'],
                                    'avg_rating': product.get('avg_rating', 0),
                                    'category': product['category']
                                })
                    if fallback_products:
                        recommendations = {
                            'recommendations': fallback_products[:6],
                            'fallback_mode': True,
                            'nearby_vendors_count': len(vendor_data)
                        }
    
    conn.close()
    return render_template('index.html', categories=categories, products=products, 
                         recommendations=recommendations, user_has_location=user_has_location)

@app.route('/product/<int:product_id>')
def product_detail(product_id):
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM products WHERE id=?', (product_id,))
    product = c.fetchone()

    # Get reviews and average rating
    c.execute('''SELECT r.*, u.name as user_name FROM reviews r 
                 JOIN users u ON r.user_id = u.id 
                 WHERE r.product_id=? ORDER BY r.created_at DESC''', (product_id,))
    reviews = c.fetchall()

    c.execute('SELECT AVG(rating) as avg_rating, COUNT(*) as review_count FROM reviews WHERE product_id=?', (product_id,))
    rating_data = c.fetchone()
    avg_rating = rating_data['avg_rating'] if rating_data['avg_rating'] else 0
    review_count = rating_data['review_count']

    conn.close()
    if not product:
        flash('Product not found.', 'error')
        return redirect(url_for('index'))
    return render_template('product_detail.html', product=product, reviews=reviews, 
                         avg_rating=avg_rating, review_count=review_count)

@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    quantity = int(request.form.get('quantity', 1))
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM products WHERE id=?', (product_id,))
    product = c.fetchone()
    conn.close()
    if not product or product['stock'] < quantity:
        flash('Not enough stock.', 'error')
        return redirect(url_for('product_detail', product_id=product_id))
    cart = session.get('cart', {})
    cart[str(product_id)] = cart.get(str(product_id), 0) + quantity
    session['cart'] = cart
    flash('Added to cart!', 'success')
    return redirect(url_for('cart'))

@app.route('/cart')
def cart():
    cart = session.get('cart', {})
    products = []
    total = 0
    conn = get_db()
    c = conn.cursor()
    for pid, qty in cart.items():
        c.execute('SELECT * FROM products WHERE id=?', (pid,))
        product = c.fetchone()
        if product:
            product = dict(product)
            product['quantity'] = qty
            product['subtotal'] = qty * product['price']
            total += product['subtotal']
            products.append(product)
    conn.close()
    return render_template('cart.html', products=products, total=total)

@app.route('/update_cart', methods=['POST'])
def update_cart():
    cart = session.get('cart', {})
    for pid in cart.keys():
        qty = int(request.form.get(f'quantity_{pid}', 1))
        if qty <= 0:
            cart.pop(pid)
        else:
            cart[pid] = qty
    session['cart'] = cart
    flash('Cart updated.', 'success')
    return redirect(url_for('cart'))

@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    cart = session.get('cart', {})
    if not cart:
        flash('Cart is empty.', 'error')
        return redirect(url_for('cart'))
    conn = get_db()
    c = conn.cursor()
    products = []
    total = 0
    for pid, qty in cart.items():
        c.execute('SELECT * FROM products WHERE id=?', (pid,))
        product = c.fetchone()
        if product and product['stock'] >= qty:
            product = dict(product)
            product['quantity'] = qty
            product['subtotal'] = qty * product['price']
            total += product['subtotal']
            products.append(product)
        else:
            flash('Not enough stock for some products.', 'error')
            return redirect(url_for('cart'))
    if request.method == 'POST':
        # Get delivery information from form
        phone_number = request.form.get('phone', '').strip()
        delivery_address = request.form.get('address', '').strip()
        
        # Validate required fields
        if not phone_number or not delivery_address:
            flash('Phone number and delivery address are required.', 'error')
            return render_template('checkout.html', products=products, total=total)
        
        # Validate phone number format
        if not validate_phone(phone_number):
            flash('Please enter a valid phone number.', 'error')
            return render_template('checkout.html', products=products, total=total)
        
        # Sanitize inputs
        phone_number = sanitize_input(phone_number)
        delivery_address = sanitize_input(delivery_address)
        
        # Generate unique transaction reference with better uniqueness guarantee
        transaction_ref = f"SP{int(time.time())}{random.randint(1000, 9999)}{str(uuid.uuid4())[:8]}"
        
        # Insert order(s) with pending status
        c.execute('SELECT id FROM users WHERE email=?', (session['user']['email'],))
        user_id = c.fetchone()['id']
        order_ids = []
        
        for product in products:
            c.execute('''INSERT INTO orders (user_id, product_id, quantity, total_price, 
                         phone_number, delivery_address, transaction_ref, status, payment_status) 
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                      (user_id, product['id'], product['quantity'], product['subtotal'], 
                       phone_number, delivery_address, transaction_ref, 'Pending', 'Pending'))
            order_ids.append(c.lastrowid)
        
        conn.commit()
        
        # Process payment with error handling
        try:
            payment_result = HdevPayment.pay(
                tel=phone_number,
                amount=int(total),
                transaction_ref=transaction_ref,
                link=request.url_root
            )
        except Exception as e:
            flash('Payment service is temporarily unavailable. Please try again later.', 'error')
            # Clean up pending orders
            for order_id in order_ids:
                c.execute('UPDATE orders SET payment_status=?, status=? WHERE id=?', ('Failed', 'Cancelled', order_id))
            conn.commit()
            conn.close()
            return render_template('checkout.html', products=products, total=total)
        
        if payment_result and payment_result.get('status') == 'success':
            # Payment initiated successfully, update order status
            for order_id in order_ids:
                c.execute('UPDATE orders SET payment_status=? WHERE id=?', ('Processing', order_id))
            
            # Update stock only after successful payment initiation
            for product in products:
                c.execute('UPDATE products SET stock=stock-? WHERE id=?', (product['quantity'], product['id']))
            
            conn.commit()
            
            # Send order confirmation email
            order_html = f"""
            <h2>Order Confirmation - Smart Poultry</h2>
            <p>Dear {session['user']['name']},</p>
            <p>Thank you for your order! Here are your order details:</p>
            <p><strong>Transaction Reference:</strong> {transaction_ref}</p>
            <table border="1" style="border-collapse: collapse;">
            <tr><th>Product</th><th>Quantity</th><th>Price</th></tr>
            """
            for product in products:
                order_html += f"<tr><td>{product['name']}</td><td>{product['quantity']}</td><td>{product['subtotal']:,.0f} Rwf</td></tr>"
            order_html += f"""
            </table>
            <p><strong>Total: {total:,.0f} Rwf</strong></p>
            <p><strong>Delivery Address:</strong> {delivery_address}</p>
            <p><strong>Phone Number:</strong> {phone_number}</p>
            <p>Payment is being processed. You will receive a payment confirmation shortly.</p>
            <p>Best regards,<br>Smart Poultry Team</p>
            """
            
            send_email(session['user']['email'], "Order Confirmation - Smart Poultry", order_html)
            
            session['cart'] = {}
            
            # Redirect to payment waiting page instead of showing immediate success
            conn.close()
            return redirect(url_for('payment_waiting', transaction_ref=transaction_ref))
            
        else:
            # Payment failed, update order status and don't reduce stock
            for order_id in order_ids:
                c.execute('UPDATE orders SET payment_status=?, status=? WHERE id=?', ('Failed', 'Cancelled', order_id))
            conn.commit()
            flash('Payment processing failed. Please try again.', 'error')
            return render_template('checkout.html', products=products, total=total)
        
        conn.close()
        return redirect(url_for('index'))
    conn.close()
    return render_template('checkout.html', products=products, total=total)

# Payment verification routes
@app.route('/verify_payment/<transaction_ref>')
@login_required
def verify_payment(transaction_ref):
    """Verify payment status and update orders accordingly"""
    try:
        payment_result = HdevPayment.get_pay(transaction_ref)
    except Exception as e:
        flash('Unable to verify payment status at this time. Please try again later.', 'error')
        return redirect(url_for('user_profile'))
    
    if payment_result:
        conn = get_db()
        c = conn.cursor()
        
        # Get orders with this transaction reference
        c.execute('SELECT * FROM orders WHERE transaction_ref=?', (transaction_ref,))
        orders = c.fetchall()
        
        if payment_result.get('status') == 'success':
            # Payment confirmed, update orders
            for order in orders:
                c.execute('UPDATE orders SET payment_status=?, status=? WHERE transaction_ref=?', 
                         ('Completed', 'Confirmed', transaction_ref))
            
            conn.commit()
            flash('Payment confirmed! Your order has been processed.', 'success')
            
            # Send payment confirmation email
            c.execute('SELECT email, name FROM users WHERE id=?', (orders[0]['user_id'],))
            user = c.fetchone()
            
            confirmation_html = f"""
            <h2>Payment Confirmation - Smart Poultry</h2>
            <p>Dear {user['name']},</p>
            <p>Your payment has been confirmed!</p>
            <p><strong>Transaction Reference:</strong> {transaction_ref}</p>
            <p>Your order is now being processed and will be delivered soon.</p>
            <p>Best regards,<br>Smart Poultry Team</p>
            """
            
            send_email(user['email'], "Payment Confirmed - Smart Poultry", confirmation_html)
            
        elif payment_result.get('status') == 'failed':
            # Payment failed, cancel orders and restore stock
            for order in orders:
                c.execute('UPDATE orders SET payment_status=?, status=? WHERE transaction_ref=?', 
                         ('Failed', 'Cancelled', transaction_ref))
                # Restore stock
                c.execute('UPDATE products SET stock=stock+? WHERE id=?', 
                         (order['quantity'], order['product_id']))
            
            conn.commit()
            flash('Payment failed. Order has been cancelled and stock restored.', 'error')
        
        conn.close()
        
    return redirect(url_for('user_profile'))

@app.route('/payment_waiting/<transaction_ref>')
@login_required
def payment_waiting(transaction_ref):
    """Payment waiting page with loading and status polling"""
    return render_template('payment_waiting.html', transaction_ref=transaction_ref)

@app.route('/api/payment_status/<transaction_ref>')
def check_payment_status(transaction_ref):
    """API endpoint to check payment status"""
    try:
        payment_result = HdevPayment.get_pay(transaction_ref)
    except Exception as e:
        return jsonify({
            'status': 'error',
            'transaction_ref': transaction_ref,
            'message': 'Payment service temporarily unavailable'
        }), 503
    
    if payment_result:
        # Update database if payment is completed
        if payment_result.get('status') in ['success', 'failed']:
            conn = get_db()
            c = conn.cursor()
            
            # Get orders with this transaction reference
            c.execute('SELECT * FROM orders WHERE transaction_ref=?', (transaction_ref,))
            orders = c.fetchall()
            
            if payment_result.get('status') == 'success':
                # Payment confirmed, update orders
                for order in orders:
                    c.execute('UPDATE orders SET payment_status=?, status=? WHERE transaction_ref=?', 
                             ('Completed', 'Confirmed', transaction_ref))
                
                conn.commit()
                
                # Send payment confirmation email
                if orders:
                    c.execute('SELECT email, name FROM users WHERE id=?', (orders[0]['user_id'],))
                    user = c.fetchone()
                    
                    confirmation_html = f"""
                    <h2>Payment Confirmation - Smart Poultry</h2>
                    <p>Dear {user['name']},</p>
                    <p>Your payment has been confirmed!</p>
                    <p><strong>Transaction Reference:</strong> {transaction_ref}</p>
                    <p>Your order is now being processed and will be delivered soon.</p>
                    <p>Best regards,<br>Smart Poultry Team</p>
                    """
                    
                    send_email(user['email'], "Payment Confirmed - Smart Poultry", confirmation_html)
                    
            elif payment_result.get('status') == 'failed':
                # Payment failed, cancel orders and restore stock
                for order in orders:
                    c.execute('UPDATE orders SET payment_status=?, status=? WHERE transaction_ref=?', 
                             ('Failed', 'Cancelled', transaction_ref))
                    # Restore stock
                    c.execute('UPDATE products SET stock=stock+? WHERE id=?', 
                             (order['quantity'], order['product_id']))
                
                conn.commit()
            
            conn.close()
        
        return jsonify({
            'status': payment_result.get('status', 'unknown'),
            'transaction_ref': transaction_ref,
            'message': payment_result.get('message', '')
        })
    else:
        return jsonify({
            'status': 'error',
            'transaction_ref': transaction_ref,
            'message': 'Unable to check payment status'
        }), 400

# Login page (form + Google OAuth)
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        ip_address = request.remote_addr
        
        # Check rate limiting
        if check_rate_limit(email, ip_address):
            flash('Too many failed login attempts. Please try again in 15 minutes.', 'error')
            return render_template('login.html')
        
        conn = get_db()
        c = conn.cursor()
        c.execute('SELECT * FROM users WHERE email=?', (email,))
        user = c.fetchone()
        
        # Debug: Check if user exists and log details
        print(f"DEBUG: User lookup for {email}: {user is not None}")
        if user:
            print(f"DEBUG: User found - Name: {user['name']}, Role: {user['role']}, Has password: {user['password'] is not None}")
            
        if user and user['password'] and check_password_hash(user['password'], password):
            print(f"DEBUG: Password check passed for {email}")
            if not user['is_active']:
                conn.close()
                log_login_attempt(email, ip_address, False)
                flash('Account is deactivated. Please contact administrator.', 'error')
                return render_template('login.html')
                
            # Update last login before closing connection
            c.execute('UPDATE users SET last_login=CURRENT_TIMESTAMP WHERE email=?', (email,))
            conn.commit()
            conn.close()

            # Log successful login
            log_login_attempt(email, ip_address, True)

            session['user'] = {
                'name': user['name'], 
                'email': user['email'], 
                'picture': '',
                'role': user['role'],
                'user_id': user['id']
            }
            session.permanent = True  # Make session permanent
            session.modified = True  # Ensure session is saved
            flash(f'Welcome back, {user["name"]}! Logged in as {user["role"].replace("_", " ").title()}', 'success')

            # Redirect based on role
            if user['role'] == 'vendor':
                return redirect(url_for('vendor_dashboard'))
            else:
                return redirect(url_for('index'))
        else:
            conn.close()
            print(f"DEBUG: Login failed for {email} - User exists: {user is not None}, Has password: {user['password'] is not None if user else False}")
            log_login_attempt(email, ip_address, False)
            flash('Invalid email or password.', 'error')
    return render_template('login.html')

# Google OAuth login
@app.route('/login/google')
def login_google():
    redirect_uri = url_for('authorize', _external=True)
    return google.authorize_redirect(redirect_uri)


@app.route('/authorize')
def authorize():
    token = google.authorize_access_token()
    userinfo = google.get('userinfo').json()
    session['user'] = {
        'name': userinfo['name'],
        'email': userinfo['email'],
        'picture': userinfo.get('picture', '')
    }
    # Insert/update user in DB
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id FROM users WHERE email=?', (userinfo['email'],))
    user = c.fetchone()
    if user:
        c.execute('UPDATE users SET name=? WHERE email=?', (userinfo['name'], userinfo['email']))
    else:
        c.execute('INSERT INTO users (name, email) VALUES (?, ?)', (userinfo['name'], userinfo['email']))
    conn.commit()
    conn.close()
    flash('Logged in with Google!', 'success')
    return redirect(url_for('index'))

# Signup page (form + Google OAuth)
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        role = request.form.get('role', 'customer')
        phone = request.form.get('phone', '')
        address = request.form.get('address', '')
        vendor_company = request.form.get('vendor_company', '') if role == 'vendor' else None

        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return render_template('signup.html')

        # Validate password strength
        is_strong, message = validate_password_strength(password)
        if not is_strong:
            flash(message, 'error')
            return render_template('signup.html')

        conn = get_db()
        c = conn.cursor()
        c.execute('SELECT * FROM users WHERE email=?', (email,))
        if c.fetchone():
            flash('Email already registered.', 'error')
        else:
            hashed_password = generate_password_hash(password)
            c.execute('''INSERT INTO users (name, email, password, role, phone, address, vendor_company, email_verified) 
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?)''', 
                      (name, email, hashed_password, role, phone, address, vendor_company, False))
            conn.commit()

            # Get user ID for verification email
            c.execute('SELECT id FROM users WHERE email=?', (email,))
            user_id = c.fetchone()['id']

            # Generate email verification token
            token = generate_reset_token()
            expires_at = datetime.now() + timedelta(hours=24)
            c.execute('''INSERT INTO email_verification_tokens (user_id, token, expires_at) 
                         VALUES (?, ?, ?)''', (user_id, token, expires_at))
            conn.commit()

            # Send verification email
            verification_link = f"http://172.31.77.130:5000/verify-email/{token}"
            email_body = f"""
            <h2>Email Verification - Smart Poultry</h2>
            <p>Dear {name},</p>
            <p>Thank you for signing up! Please verify your email address by clicking the link below:</p>
            <p><a href="{verification_link}" style="background-color: #003366; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">Verify Email Address</a></p>
            <p>This link will expire in 24 hours.</p>
            <p>If you didn't create this account, please ignore this email.</p>
            <p>Best regards,<br>Smart Poultry Team</p>
            """
            send_email(email, "Verify Your Email - Smart Poultry", email_body)

            role_display = role.replace('_', ' ').title()
            flash(f'Account created as {role_display}! Please check your email to verify your account.', 'success')
            conn.close()
            return redirect(url_for('login'))
        conn.close()
    return render_template('signup.html')

# Google OAuth for signup (same as login)
@app.route('/signup/google')
def signup_google():
    redirect_uri = url_for('authorize', _external=True)
    return google.authorize_redirect(redirect_uri)

@app.route('/logout')
def logout():
    session.pop('user', None)
    flash('Logged out.', 'success')
    return redirect(url_for('index'))


@app.route('/vendor/dashboard')
@login_required
def vendor_dashboard():
    # Debug session and role
    if 'user' not in session:
        flash('Please log in to access the vendor dashboard.', 'error')
        return redirect(url_for('login'))
    
    user_role = get_user_role()
    print(f"DEBUG: User role: {user_role}, Session user: {session.get('user', {})}")
    

    # Vendor dashboard is only for vendors; permission system removed
    
    conn = get_db()
    c = conn.cursor()
    vendor_id = session['user']['user_id']

    # Get vendor data including location
    c.execute('SELECT * FROM users WHERE id = ?', (vendor_id,))
    vendor_data = c.fetchone()

    # Get vendor's products
    c.execute('SELECT * FROM products WHERE vendor_id = ?', (vendor_id,))
    products = c.fetchall()

    # Get vendor's orders
    c.execute('''SELECT o.*, p.name as product_name, u.name as customer_name 
                 FROM orders o 
                 JOIN products p ON o.product_id = p.id 
                 JOIN users u ON o.user_id = u.id 
                 WHERE p.vendor_id = ? ORDER BY o.id DESC''', (vendor_id,))
    orders = c.fetchall()

    conn.close()
    return render_template('vendor_dashboard.html', products=products, orders=orders, vendor_data=vendor_data)

@app.route('/vendor/add_product', methods=['POST'])
@login_required
def vendor_add_product():
    if get_user_role() != 'vendor':
        flash('Access denied: Vendors only.', 'error')
        return redirect(url_for('index'))
    
    try:
        name = sanitize_input(request.form.get('name', ''))
        description = sanitize_input(request.form.get('description', ''))
        price = float(request.form.get('price', 0))
        category = sanitize_input(request.form.get('category', ''))
        stock = int(request.form.get('stock', 0))
        
        # Handle image upload
        image = request.files.get('image')
        image_filename = 'default.jpg'
        
        if image and image.filename:
            image_filename = secure_filename(image.filename)
            image.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))
        
        vendor_id = session['user']['user_id']
        
        conn = get_db()
        c = conn.cursor()
        c.execute('''INSERT INTO products (name, description, price, category, stock, image, vendor_id, is_approved) 
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                  (name, description, price, category, stock, image_filename, vendor_id, 1))
        conn.commit()
        conn.close()
        
        flash('Product added successfully!', 'success')
    except Exception as e:
        flash(f'Error adding product: {str(e)}', 'error')
    
    return redirect(url_for('vendor_dashboard'))

@app.route('/vendor/edit_product/<int:product_id>', methods=['GET', 'POST'])
@login_required
def vendor_edit_product(product_id):
    if get_user_role() != 'vendor':
        flash('Access denied: Vendors only.', 'error')
        return redirect(url_for('index'))
    
    conn = get_db()
    c = conn.cursor()
    vendor_id = session['user']['user_id']
    
    # Verify the product belongs to this vendor
    c.execute('SELECT * FROM products WHERE id=? AND vendor_id=?', (product_id, vendor_id))
    product = c.fetchone()
    
    if not product:
        conn.close()
        flash('Product not found or access denied.', 'error')
        return redirect(url_for('vendor_dashboard'))
    
    if request.method == 'POST':
        try:
            name = sanitize_input(request.form.get('name', ''))
            description = sanitize_input(request.form.get('description', ''))
            price = float(request.form.get('price', 0))
            category = sanitize_input(request.form.get('category', ''))
            stock = int(request.form.get('stock', 0))
            
            # Handle image upload
            image = request.files.get('image')
            image_filename = product['image']
            
            if image and image.filename:
                image_filename = secure_filename(image.filename)
                image.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))
            
            c.execute('''UPDATE products SET name=?, description=?, price=?, category=?, stock=?, image=? 
                         WHERE id=? AND vendor_id=?''',
                      (name, description, price, category, stock, image_filename, product_id, vendor_id))
            conn.commit()
            conn.close()
            
            flash('Product updated successfully!', 'success')
            return redirect(url_for('vendor_dashboard'))
        except Exception as e:
            conn.close()
            flash(f'Error updating product: {str(e)}', 'error')
            return redirect(url_for('vendor_dashboard'))
    
    conn.close()
    return render_template('edit_product.html', product=product)

@app.route('/vendor/delete_product/<int:product_id>', methods=['POST'])
@login_required
def vendor_delete_product(product_id):
    if get_user_role() != 'vendor':
        flash('Access denied: Vendors only.', 'error')
        return redirect(url_for('index'))
    
    conn = get_db()
    c = conn.cursor()
    vendor_id = session['user']['user_id']
    
    # Verify the product belongs to this vendor
    c.execute('SELECT * FROM products WHERE id=? AND vendor_id=?', (product_id, vendor_id))
    product = c.fetchone()
    
    if product:
        c.execute('DELETE FROM products WHERE id=? AND vendor_id=?', (product_id, vendor_id))
        conn.commit()
        flash('Product deleted successfully!', 'success')
    else:
        flash('Product not found or access denied.', 'error')
    
    conn.close()
    return redirect(url_for('vendor_dashboard'))

# Super Admin Routes
@app.route('/super_admin')
@login_required
def super_admin():
    if get_user_role() != 'super_admin':
        flash('Access denied: Super Admins only.', 'error')
        return redirect(url_for('index'))
    
    conn = get_db()
    c = conn.cursor()
    
    # Get all users
    c.execute('SELECT * FROM users ORDER BY created_at DESC')
    users = c.fetchall()
    
    # Get role statistics
    c.execute('''SELECT role, COUNT(*) as count FROM users 
                 WHERE is_active = 1 
                 GROUP BY role 
                 ORDER BY count DESC''')
    role_stats = c.fetchall()
    
    # Get current API key status (masked for security)
    api_key = os.environ.get('OPENROUTER_API_KEY', '')
    api_key_configured = bool(api_key)
    api_key_preview = f"{api_key[:8]}...{api_key[-4:]}" if len(api_key) > 12 else "Not configured"
    
    conn.close()
    return render_template('super_admin.html', users=users, role_stats=role_stats, 
                         api_key_configured=api_key_configured, api_key_preview=api_key_preview)

@app.route('/super_admin/change_role/<int:user_id>', methods=['POST'])
@login_required
def super_admin_change_role(user_id):
    if get_user_role() != 'super_admin':
        flash('Access denied: Super Admins only.', 'error')
        return redirect(url_for('index'))
    
    new_role = request.form.get('role')
    if new_role not in ['super_admin', 'vendor', 'customer']:
        flash('Invalid role.', 'error')
        return redirect(url_for('super_admin'))
    
    conn = get_db()
    c = conn.cursor()
    c.execute('UPDATE users SET role=? WHERE id=?', (new_role, user_id))
    conn.commit()
    conn.close()
    
    flash('User role updated successfully.', 'success')
    return redirect(url_for('super_admin'))

@app.route('/super_admin/toggle_user/<int:user_id>')
@login_required
def super_admin_toggle_user(user_id):
    if get_user_role() != 'super_admin':
        flash('Access denied: Super Admins only.', 'error')
        return redirect(url_for('index'))
    
    # Prevent super admin from deactivating themselves
    if user_id == session['user']['user_id']:
        flash('You cannot deactivate your own account.', 'error')
        return redirect(url_for('super_admin'))
    
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT is_active FROM users WHERE id=?', (user_id,))
    user = c.fetchone()
    
    if user:
        new_status = 0 if user['is_active'] else 1
        c.execute('UPDATE users SET is_active=? WHERE id=?', (new_status, user_id))
        conn.commit()
        status_text = 'activated' if new_status else 'deactivated'
        flash(f'User {status_text} successfully.', 'success')
    else:
        flash('User not found.', 'error')
    
    conn.close()
    return redirect(url_for('super_admin'))

@app.route('/super_admin/update_api_key', methods=['POST'])
@login_required
def super_admin_update_api_key():
    if get_user_role() != 'super_admin':
        flash('Access denied: Super Admins only.', 'error')
        return redirect(url_for('index'))
    
    api_key = request.form.get('api_key', '').strip()
    
    if not api_key:
        flash('API key cannot be empty.', 'error')
        return redirect(url_for('super_admin'))
    
    # Save API key to environment variable (Replit Secrets)
    # This requires using Replit's secrets management
    try:
        # Update the environment variable for the current session
        os.environ['OPENROUTER_API_KEY'] = api_key
        
        # Write to .env file for persistence (not committed to git due to .gitignore)
        with open('.env', 'w') as f:
            f.write(f'OPENROUTER_API_KEY={api_key}\n')
        
        flash('OpenRouter API key updated successfully! The key is stored securely and will not be committed to GitHub.', 'success')
    except Exception as e:
        flash(f'Error saving API key: {str(e)}', 'error')
    
    return redirect(url_for('super_admin'))

# Static images
@app.route('/static/images/<filename>')
def images(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# User Profile and Order Management
@app.route('/profile')
@login_required
def user_profile():
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE email=?', (session['user']['email'],))
    user_data = c.fetchone()
    user_id = user_data['id']
    c.execute('''SELECT o.*, p.name, p.image FROM orders o 
                 JOIN products p ON o.product_id = p.id 
                 WHERE o.user_id=? ORDER BY o.id DESC''', (user_id,))
    orders = c.fetchall()
    conn.close()
    return render_template('profile.html', orders=orders, user_data=user_data)

@app.route('/update_location', methods=['POST'])
@login_required
def update_location():
    """Update user location for AI recommendations"""
    try:
        city = request.form.get('city', '').strip()
        country = request.form.get('country', '').strip()
        latitude = request.form.get('latitude', '').strip()
        longitude = request.form.get('longitude', '').strip()
        
        # Convert coordinates to float if provided
        lat_val = float(latitude) if latitude else None
        lon_val = float(longitude) if longitude else None
        
        # Validate coordinates if provided
        if lat_val is not None and (lat_val < -90 or lat_val > 90):
            flash('Latitude must be between -90 and 90 degrees.', 'error')
            return redirect(url_for('user_profile'))
        
        if lon_val is not None and (lon_val < -180 or lon_val > 180):
            flash('Longitude must be between -180 and 180 degrees.', 'error')
            return redirect(url_for('user_profile'))
        
        # Update user location in database
        conn = get_db()
        c = conn.cursor()
        c.execute('''UPDATE users SET city=?, country=?, latitude=?, longitude=? 
                     WHERE email=?''', 
                  (city, country, lat_val, lon_val, session['user']['email']))
        conn.commit()
        conn.close()
        
        flash('Location updated successfully! You will now receive personalized recommendations.', 'success')
        
    except ValueError:
        flash('Please enter valid latitude and longitude values.', 'error')
    except Exception as e:
        flash('Error updating location. Please try again.', 'error')
        print(f"Error updating location: {e}")
    
    return redirect(url_for('user_profile'))

@app.route('/order/<int:order_id>')
@login_required
def order_detail(order_id):
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id FROM users WHERE email=?', (session['user']['email'],))
    user_id = c.fetchone()['id']
    c.execute('''SELECT o.*, p.name, p.description, p.image FROM orders o 
                 JOIN products p ON o.product_id = p.id 
                 WHERE o.id=? AND o.user_id=?''', (order_id, user_id))
    order = c.fetchone()
    conn.close()
    if not order:
        flash('Order not found.', 'error')
        return redirect(url_for('user_profile'))
    return render_template('order_detail.html', order=order)


    # admin order management routes removed (admin/manager/staff logic removed)

# Search functionality
@app.route('/search')
def search():
    query = request.args.get('q', '')
    if not query:
        return redirect(url_for('index'))

    conn = get_db()
    c = conn.cursor()
    c.execute('''SELECT * FROM products WHERE 
                 name LIKE ? OR description LIKE ? OR category LIKE ?''', 
              (f'%{query}%', f'%{query}%', f'%{query}%'))
    products = c.fetchall()
    conn.close()
    return render_template('search_results.html', products=products, query=query)


# API endpoints for frontend interactions
@app.route('/api/cart/count')
def api_cart_count():
    cart = session.get('cart', {})
    count = sum(cart.values())
    return {'count': count}

@app.route('/api/products/<int:product_id>/stock')
def api_product_stock(product_id):
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT stock FROM products WHERE id=?', (product_id,))
    result = c.fetchone()
    conn.close()
    if result:
        return {'stock': result['stock']}
    return {'error': 'Product not found'}, 404

@app.route('/api/recommendations')
@login_required
def api_get_recommendations():
    """API endpoint to get AI-powered product recommendations for the current user"""
    try:
        # Get current user info
        conn = get_db()
        c = conn.cursor()
        c.execute('SELECT * FROM users WHERE email=?', (session['user']['email'],))
        user = c.fetchone()
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        user_data = dict(user)
        user_id = user['id']
        
        # Check if user has location data
        if not user['latitude'] or not user['longitude']:
            # Return fallback recommendations without location
            c.execute('''SELECT p.*, u.name as vendor_name, u.vendor_company,
                         AVG(r.rating) as avg_rating, COUNT(r.id) as review_count
                         FROM products p 
                         JOIN users u ON p.vendor_id = u.id 
                         LEFT JOIN reviews r ON p.id = r.product_id 
                         WHERE p.is_approved = 1 AND p.stock > 0 
                         GROUP BY p.id 
                         ORDER BY avg_rating DESC, review_count DESC 
                         LIMIT 6''')
            fallback_products = c.fetchall()
            conn.close()
            
            return jsonify({
                'recommendations': [
                    {
                        'product_id': p['id'],
                        'product_name': p['name'],
                        'vendor_name': p['vendor_name'],
                        'reason': 'Popular product with high ratings',
                        'distance_km': 'Unknown',
                        'confidence_score': 80,
                        'price': p['price'],
                        'image': p['image'],
                        'avg_rating': float(p['avg_rating']) if p['avg_rating'] else 0,
                        'category': p['category']
                    } for p in fallback_products
                ],
                'fallback_mode': True,
                'message': 'Please update your location in your profile for personalized recommendations'
            })
        
        # Get user preferences based on purchase history
        user_preferences = get_user_preferences(user_id)
        
        # Get nearby vendors and their products
        nearby_vendors = get_nearby_vendors_and_products(
            user['latitude'], 
            user['longitude'], 
            max_distance=50
        )
        
        if not nearby_vendors:
            # No vendors nearby, expand search radius
            nearby_vendors = get_nearby_vendors_and_products(
                user['latitude'], 
                user['longitude'], 
                max_distance=100
            )
        
        # Get all products for recommendation processing
        c.execute('SELECT * FROM products WHERE stock > 0 AND is_approved = 1')
        product_data = [dict(row) for row in c.fetchall()]
        
        # Get AI-powered recommendations
        recommendations = get_openrouter_recommendation(user_data, nearby_vendors, product_data, user_preferences)
        
        conn.close()
        return jsonify(recommendations)
    except Exception as e:
        print(f"Error in api_get_recommendations: {e}")
        return jsonify({'error': 'Internal server error'}), 500


# Standard Flask app run block
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
