from flask import Flask, render_template, request, redirect, url_for, jsonify, send_file
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import os
from datetime import datetime
import pandas as pd
import io
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

# Initialize App
app = Flask(__name__)

# --- ADD THIS LINE HERE ---
app.config['SECRET_KEY'] = 'my-secret-key-1234'  # You can write anything here

# Database Configuration (SQLite)
basedir = os.path.abspath(os.path.dirname(__file__))

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'shipping.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Initialize Database
db = SQLAlchemy(app)

# Initialize Login Manager
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login' # Where to send users who aren't logged in

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- MODELS ---

class ShippingBill(db.Model):
    """The Master Table: Holds general shipment info."""
    id = db.Column(db.Integer, primary_key=True)
    sb_number = db.Column(db.String(50), nullable=False)
    sb_date = db.Column(db.Date)
    exporter_name = db.Column(db.String(100), nullable=False)
    iec_code = db.Column(db.String(50))
    consignee_name = db.Column(db.String(100))
    port_of_loading = db.Column(db.String(50))
    port_of_discharge = db.Column(db.String(50))
    invoice_number = db.Column(db.String(50))
    currency = db.Column(db.String(10))
    exchange_rate = db.Column(db.Float, default=1.0)
    total_fob_value = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False) # Soft delete flag

    # Relationship to Items
    items = db.relationship('ShippingBillItem', backref='bill', lazy=True, cascade="all, delete-orphan")

class ShippingBillItem(db.Model):
    """The Detail Table: Holds products inside a shipment."""
    id = db.Column(db.Integer, primary_key=True)
    shipping_bill_id = db.Column(db.Integer, db.ForeignKey('shipping_bill.id'), nullable=False)
    hs_code = db.Column(db.String(20))
    product_name = db.Column(db.String(200))
    quantity = db.Column(db.Float)
    unit_price = db.Column(db.Float)
    total_amount = db.Column(db.Float)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
        
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

# Create the Database file
with app.app_context():
    db.create_all()

# --- ROUTES (Placeholders) ---
# --- HOME / DASHBOARD ROUTE ---
@app.route('/')
@login_required
def home():
    # This tells Flask to load the HTML file instead of just showing text
    return render_template('home.html')

# --- AUTH ROUTES ---
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        # Check if user exists
        if User.query.filter_by(username=username).first():
            return "User already exists!"
            
        new_user = User(username=username)
        new_user.set_password(password) # Hash the password
        db.session.add(new_user)
        db.session.commit()
        
        login_user(new_user)
        return redirect(url_for('home'))
        
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('home'))
        else:
            return "Invalid Credentials" # Keep it simple for now
            
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# --- ROUTE TO SHOW THE FORM ---
@app.route('/create_bill')
@login_required
def create_bill():
    return render_template('form.html')

# --- ROUTE TO SAVE DATA (The "Action" of the form) ---
@app.route('/submit_bill', methods=['POST'])
@login_required
def submit_bill():
    # 1. Get Master Data
    sb_num = request.form.get('sb_number')
    exp_name = request.form.get('exporter_name')
    date_str = request.form.get('sb_date') # Comes in as 'YYYY-MM-DD'
    if date_str:
        bill_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    else:
        bill_date = datetime.utcnow().date() # Default to today if empty

    # Create the Master Object
    new_bill = ShippingBill(
        sb_number=sb_num,
        sb_date=bill_date,  # <--- Save the date here
        exporter_name=exp_name,
        iec_code=request.form.get('iec_code'),
        consignee_name=request.form.get('consignee_name'),
        port_of_loading=request.form.get('port_of_loading'),
        port_of_discharge=request.form.get('port_of_discharge'),
        invoice_number=request.form.get('invoice_number'),
        currency=request.form.get('currency'),
        total_fob_value=0
    )

    # 2. Get Item Data (Lists because of the [] in HTML)
    hs_codes = request.form.getlist('hs_code[]')
    products = request.form.getlist('product_name[]')
    quantities = request.form.getlist('quantity[]')
    prices = request.form.getlist('unit_price[]')
    totals = request.form.getlist('total_amount[]')

    # 3. Loop through items and add them
    bill_total = 0
    
    # We zip them together to loop through all lists at once
    for i in range(len(hs_codes)):
        # Only add if product name is not empty
        if products[i]: 
            qty = float(quantities[i]) if quantities[i] else 0
            price = float(prices[i]) if prices[i] else 0
            line_total = float(totals[i]) if totals[i] else 0
            
            bill_total += line_total

            item = ShippingBillItem(
                hs_code=hs_codes[i],
                product_name=products[i],
                quantity=qty,
                unit_price=price,
                total_amount=line_total
            )
            # Link item to the bill
            new_bill.items.append(item)

    # 4. Update total value and Save to DB
    new_bill.total_fob_value = bill_total
    
    db.session.add(new_bill)
    db.session.commit()

    return redirect(url_for('home'))

# --- ROUTE: VIEW ALL BILLS ---
@app.route('/view_bills')
@login_required
def view_bills():
    # Fetch all bills where is_deleted is False (Active bills only)
    bills = ShippingBill.query.filter_by(is_deleted=False).all()
    return render_template('view_bills.html', bills=bills)

# --- ROUTE: VIEW SPECIFIC BILL DETAILS ---
@app.route('/bill/<int:id>')
@login_required
def bill_detail(id):
    # Fetch one bill by ID, or show 404 error if not found
    bill = ShippingBill.query.get_or_404(id)
    return render_template('bill_detail.html', bill=bill)

# --- DELETE ROUTE (Soft Delete) ---
@app.route('/delete_bill/<int:id>')
@login_required
def delete_bill(id):
    bill = ShippingBill.query.get_or_404(id)
    bill.is_deleted = True  # Just mark as deleted
    db.session.commit()
    return redirect(url_for('view_bills'))

# --- EXPORT TO EXCEL ROUTE ---
@app.route('/export_bill/<int:id>')
@login_required
def export_bill(id):
    bill = ShippingBill.query.get_or_404(id)
    
    # 1. Prepare data for Excel
    data = []
    for item in bill.items:
        data.append({
            "SB Number": bill.sb_number,
            "Exporter": bill.exporter_name,
            "HS Code": item.hs_code,
            "Product": item.product_name,
            "Quantity": item.quantity,
            "Price": item.unit_price,
            "Total": item.total_amount
        })
    
    # 2. Create DataFrame (Table in memory)
    df = pd.DataFrame(data)
    
    # 3. Write to Excel file in memory (BytesIO)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    output.seek(0)
    
    return send_file(output, download_name=f"sb_{bill.sb_number}.xlsx", as_attachment=True)

# --- EXPORT TO JSON ROUTE ---
@app.route('/export_json/<int:id>')
@login_required
def export_json(id):
    bill = ShippingBill.query.get_or_404(id)
    
    # 1. Build the dictionary
    bill_data = {
        "sb_number": bill.sb_number,
        "exporter": bill.exporter_name,
        "iec_code": bill.iec_code,
        "consignee": bill.consignee_name,
        "invoice_no": bill.invoice_number,
        "total_value": bill.total_fob_value,
        "currency": bill.currency,
        "items": []
    }
    
    # 2. Add items
    for item in bill.items:
        bill_data["items"].append({
            "hs_code": item.hs_code,
            "product": item.product_name,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "total": item.total_amount
        })
        
    # 3. Return as a downloadable file
    response = jsonify(bill_data)
    response.headers["Content-Disposition"] = f"attachment; filename=sb_{bill.sb_number}.json"
    return response

# --- EDIT ROUTE (GET and POST) ---
@app.route('/edit_bill/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_bill(id):
    bill = ShippingBill.query.get_or_404(id)

    if request.method == 'POST':
        # 1. Update Master Fields
        bill.sb_number = request.form.get('sb_number')
        bill.exporter_name = request.form.get('exporter_name')
        bill.iec_code = request.form.get('iec_code')
        # ... (Add other fields here if needed) ...
        
        # 2. Replace Items: Delete old ones, add new ones
        # (This is the "Simplest" strategy mentioned in the plan)
        for old_item in bill.items:
            db.session.delete(old_item)
            
        # Add new items from form (Same logic as Create)
        hs_codes = request.form.getlist('hs_code[]')
        products = request.form.getlist('product_name[]')
        quantities = request.form.getlist('quantity[]')
        prices = request.form.getlist('unit_price[]')
        totals = request.form.getlist('total_amount[]')
        
        new_total = 0
        for i in range(len(hs_codes)):
            if products[i]:
                item = ShippingBillItem(
                    hs_code=hs_codes[i],
                    product_name=products[i],
                    quantity=float(quantities[i] or 0),
                    unit_price=float(prices[i] or 0),
                    total_amount=float(totals[i] or 0)
                )
                bill.items.append(item)
                new_total += item.total_amount
        
        bill.total_fob_value = new_total
        db.session.commit()
        return redirect(url_for('view_bills'))

    return render_template('edit_bill.html', bill=bill)

if __name__ == '__main__':
    app.run(debug=True)