from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import json
import os
import socket # เพิ่ม library เพื่อช่วยหา IP

app = Flask(__name__)

# --- CONFIGURATION ---
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'restaurant.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# [เพิ่ม] Secret Key สำหรับระบบ Login (จำเป็นต้องมี)
app.secret_key = 'secret_key_change_me_na_ja' 

db = SQLAlchemy(app)

# --- MODELS ---
class Menu(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    image = db.Column(db.String(500))

class Table(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    table_no = db.Column(db.String(10), unique=True, nullable=False)
    qr_code_url = db.Column(db.String(500))

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    table_no = db.Column(db.String(10), nullable=False)
    items = db.Column(db.Text, nullable=False)
    total_price = db.Column(db.Integer, nullable=False)
    payment_method = db.Column(db.String(50))
    status = db.Column(db.String(20), default='pending_payment') 
    created_at = db.Column(db.DateTime, default=datetime.now)

# --- ROUTES ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/customer')
def customer_page():
    return render_template('customer.html')

@app.route('/kitchen')
def kitchen_page():
    return render_template('kitchen.html')

# [แก้ไข] เพิ่มการตรวจสอบ Login ก่อนเข้าหน้า Admin
@app.route('/admin')
def admin_page():
    # บรรทัดนี้คือตัวป้องกัน: ถ้ายังไม่ล็อกอิน จะดีดกลับไปหน้า login ทันที
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('admin.html')

# [แก้ไขล่าสุด] เพิ่มรับค่า username และตรวจสอบคู่กับ password
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username') # รับค่าชื่อผู้ใช้
        password = request.form.get('password') # รับค่ารหัสผ่าน
        
        # *** ตั้ง User และ Password ตรงนี้ ***
        if username == 'admin' and password == '123': 
            session['logged_in'] = True
            return redirect(url_for('admin_page'))
        else:
            flash('ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง!', 'error')
    return render_template('login.html')

# [เพิ่ม] เส้นทางสำหรับออกจากระบบ
@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('index'))

# --- API ENDPOINTS ---
@app.route('/api/menus', methods=['GET'])
def get_menus():
    menus = Menu.query.all()
    return jsonify([{'id': m.id, 'name': m.name, 'price': m.price, 'category': m.category, 'image': m.image} for m in menus])

@app.route('/api/menus', methods=['POST'])
def add_menu():
    data = request.json
    new_menu = Menu(name=data['name'], price=data['price'], category=data['category'], image=data.get('image', ''))
    db.session.add(new_menu)
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/menus/<int:id>', methods=['PUT'])
def update_menu(id):
    menu = Menu.query.get(id)
    if not menu: return jsonify({'success': False}), 404
    data = request.json
    menu.name = data['name']
    menu.price = data['price']
    menu.category = data['category']
    menu.image = data['image']
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/menus/<int:id>', methods=['DELETE'])
def delete_menu(id):
    menu = Menu.query.get(id)
    if menu:
        db.session.delete(menu)
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False})

@app.route('/api/tables', methods=['GET'])
def get_tables():
    tables = Table.query.all()
    return jsonify([{'id': t.id, 'number': t.table_no, 'url': t.qr_code_url} for t in tables])

@app.route('/api/tables', methods=['POST'])
def add_table():
    data = request.json
    table_no = data.get('number')
    # สร้าง URL ส่วนต่อท้าย (Frontend จะเอาไปต่อกับ IP เอง)
    qr_url = f"/customer?table={table_no}"
    
    if Table.query.filter_by(table_no=table_no).first():
        return jsonify({'success': False, 'message': 'Duplicate table'}), 400

    new_table = Table(table_no=table_no, qr_code_url=qr_url)
    db.session.add(new_table)
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/tables/<int:id>', methods=['DELETE'])
def delete_table(id):
    table = Table.query.get(id)
    if table:
        db.session.delete(table)
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False})

@app.route('/api/orders', methods=['GET'])
def get_orders():
    role = request.args.get('role', 'admin')
    table_filter = request.args.get('table')

    query = Order.query
    if table_filter and table_filter != 'ALL':
        query = query.filter_by(table_no=table_filter)
    
    if role == 'kitchen':
        # ครัวเห็นเฉพาะที่จ่ายแล้วหรือกำลังทำ
        query = query.filter(Order.status.in_(['paid', 'cooking']))
    
    orders = query.order_by(Order.created_at.desc()).all()
    output = []
    for o in orders:
        try: items_json = json.loads(o.items)
        except: items_json = []
        output.append({
            'id': o.id,
            'table': o.table_no,
            'items': items_json,
            'total': o.total_price,
            'status': o.status,
            'time': o.created_at.strftime("%H:%M")
        })
    return jsonify(output)

@app.route('/api/orders', methods=['POST'])
def place_order():
    data = request.json
    new_order = Order(
        table_no=data['table'],
        items=json.dumps(data['items']),
        total_price=data['total'],
        payment_method=data['paymentMethod'],
        status='paid' # สั่งปุ๊บถือว่าจ่ายแล้ว (Mock)
    )
    db.session.add(new_order)
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/orders/<int:id>', methods=['PUT'])
def update_status(id):
    data = request.json
    order = Order.query.get(id)
    if order:
        order.status = data.get('status', order.status)
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False}), 404

@app.route('/api/orders/reset', methods=['DELETE'])
def reset_orders():
    try:
        db.session.query(Order).delete()
        db.session.commit()
        return jsonify({'success': True})
    except: return jsonify({'success': False})

def get_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        
        # ตรวจสอบว่ามีเมนูหรือยัง ถ้ายังไม่มีให้เพิ่มชุดใหญ่ 40 รายการ
        if not Menu.query.first():
            print("Seeding database with 40 menu items...")
            menus = [
                # --- จานหลัก (Main Course) 15 รายการ ---
                Menu(name='ข้าวกะเพราหมูสับไข่ดาว', price=60, category='จานหลัก', image='https://images.unsplash.com/photo-1596797038530-2c107229654b?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ข้าวผัดต้มยำทะเล', price=80, category='จานหลัก', image='https://images.unsplash.com/photo-1603064752734-4c48eff53d05?auto=format&fit=crop&w=300&q=60'),
                Menu(name='สุกี้แห้งทะเล', price=75, category='จานหลัก', image='https://images.unsplash.com/photo-1580476262798-bddd9dd90d3e?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ราดหน้าหมูหมัก', price=60, category='จานหลัก', image='https://images.unsplash.com/photo-1595267925574-884c7e60d03b?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ผัดไทยกุ้งสด', price=80, category='จานหลัก', image='https://images.unsplash.com/photo-1559314809-0d155014e29e?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ข้าวขาหมู', price=70, category='จานหลัก', image='https://images.unsplash.com/photo-1563220478-f62803b9c025?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ข้าวมันไก่ตอน', price=60, category='จานหลัก', image='https://images.unsplash.com/photo-1626804475297-411d8c6b3064?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ต้มยำกุ้ง (กับข้าว)', price=150, category='จานหลัก', image='https://images.unsplash.com/photo-1548943487-a2e4e43b485c?auto=format&fit=crop&w=300&q=60'),
                Menu(name='แกงเขียวหวานไก่', price=120, category='จานหลัก', image='https://images.unsplash.com/photo-1565557623262-b51c2513a641?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ปลากะพงทอดน้ำปลา', price=350, category='จานหลัก', image='https://images.unsplash.com/photo-1596568359553-a56de6970068?auto=format&fit=crop&w=300&q=60'),
                Menu(name='สเต็กเนื้อริบอาย', price=450, category='จานหลัก', image='https://images.unsplash.com/photo-1600891964092-4316c288032e?auto=format&fit=crop&w=300&q=60'),
                Menu(name='สปาเก็ตตี้คาโบนาร่า', price=180, category='จานหลัก', image='https://images.unsplash.com/photo-1612874742237-6526221588e3?auto=format&fit=crop&w=300&q=60'),
                Menu(name='เบอร์เกอร์เนื้อ', price=150, category='จานหลัก', image='https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=300&q=60'),
                Menu(name='พิซซ่าฮาวายเอี้ยน', price=290, category='จานหลัก', image='https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ข้าวแกงกะหรี่หมูทอด', price=160, category='จานหลัก', image='https://images.unsplash.com/photo-1594950669299-c454747b7440?auto=format&fit=crop&w=300&q=60'),

                # --- ทานเล่น (Appetizer) 10 รายการ ---
                Menu(name='เฟรนช์ฟรายส์', price=59, category='ทานเล่น', image='https://images.unsplash.com/photo-1630384060421-cb20d0e0649d?auto=format&fit=crop&w=300&q=60'),
                Menu(name='นักเก็ตไก่ (6 ชิ้น)', price=69, category='ทานเล่น', image='https://images.unsplash.com/photo-1563805042-7684c019e1cb?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ปีกไก่ทอดเกลือ', price=89, category='ทานเล่น', image='https://images.unsplash.com/photo-1569691105751-88df003de7a4?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ชีสบอล', price=79, category='ทานเล่น', image='https://images.unsplash.com/photo-1528751012705-465492d1920e?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ยำวุ้นเส้นหมูสับ', price=90, category='ทานเล่น', image='https://images.unsplash.com/photo-1582218433367-9c84e1b5f10a?auto=format&fit=crop&w=300&q=60'),
                Menu(name='เกี๊ยวซ่าทอด', price=69, category='ทานเล่น', image='https://images.unsplash.com/photo-1558985250-27a406d64cb3?auto=format&fit=crop&w=300&q=60'),
                Menu(name='หมูยอทอด', price=50, category='ทานเล่น', image='https://images.unsplash.com/photo-1626645738196-c2a7c87a8f58?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ทอดมันกุ้ง', price=120, category='ทานเล่น', image='https://images.unsplash.com/photo-1616231940176-749e79f61099?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ขนมปังกระเทียม', price=49, category='ทานเล่น', image='https://images.unsplash.com/photo-1573140247632-f84660f67627?auto=format&fit=crop&w=300&q=60'),
                Menu(name='สลัดผักรวม', price=89, category='ทานเล่น', image='https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=300&q=60'),

                # --- เครื่องดื่ม (Drink) 15 รายการ ---
                Menu(name='น้ำเปล่า', price=15, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1548839140-29a749e1cf4d?auto=format&fit=crop&w=300&q=60'),
                Menu(name='โค้ก (กระป๋อง)', price=25, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1622483767028-3f66f32aef97?auto=format&fit=crop&w=300&q=60'),
                Menu(name='เป๊ปซี่ (กระป๋อง)', price=25, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1629203851122-3726ecdf080e?auto=format&fit=crop&w=300&q=60'),
                Menu(name='สไปรท์', price=25, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1625772299848-391b6a87d7b3?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ชามะนาว', price=45, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ชาไทยเย็น', price=50, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1571328003758-4a3921661729?auto=format&fit=crop&w=300&q=60'),
                Menu(name='กาแฟเย็น (เอสเพรสโซ่)', price=60, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1517701604599-bb29b5c7dd5b?auto=format&fit=crop&w=300&q=60'),
                Menu(name='ลาเต้เย็น', price=65, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1461023058943-07fcbe16d735?auto=format&fit=crop&w=300&q=60'),
                Menu(name='คาปูชิโน่ร้อน', price=55, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1572442388796-11668a67e53d?auto=format&fit=crop&w=300&q=60'),
                Menu(name='โกโก้เย็น', price=60, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1544787219-7f47ccb76574?auto=format&fit=crop&w=300&q=60'),
                Menu(name='น้ำส้มคั้นสด', price=70, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1613478223719-2ab802602423?auto=format&fit=crop&w=300&q=60'),
                Menu(name='น้ำแตงโมปั่น', price=65, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1589984662646-e7b2e4962f18?auto=format&fit=crop&w=300&q=60'),
                Menu(name='สมูทตี้สตรอว์เบอร์รี', price=80, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1623594917402-46b539462a69?auto=format&fit=crop&w=300&q=60'),
                Menu(name='เบียร์สิงห์ (ขวดเล็ก)', price=90, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1620023646696-6cb029671e6d?auto=format&fit=crop&w=300&q=60'),
                Menu(name='เบียร์ช้าง (ขวดเล็ก)', price=85, category='เครื่องดื่ม', image='https://images.unsplash.com/photo-1616060197779-22cb984c1613?auto=format&fit=crop&w=300&q=60')
            ]
            db.session.add_all(menus)
            db.session.commit()
            print("Database seeded successfully!")
            
    ip_address = get_ip()
    print(f"\n --- SYSTEM READY ---")
    print(f" 1. เข้าใช้งานที่เครื่องนี้: http://localhost:5000")
    print(f" 2. *** สำคัญ *** เพื่อให้สแกน QR ได้ ต้องเข้าผ่าน IP: http://{ip_address}:5000")
    print(f" --------------------\n")
    
    # host='0.0.0.0' เพื่อให้เครื่องอื่นในวง LAN เข้าถึงได้
    app.run(host='0.0.0.0', debug=True, port=5000)