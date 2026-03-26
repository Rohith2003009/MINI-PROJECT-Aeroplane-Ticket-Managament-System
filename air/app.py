from flask import Flask, render_template, request, redirect, session, send_file, flash
from pymongo import MongoClient
from bson.objectid import ObjectId
from reportlab.pdfgen import canvas
import datetime, io, random

app = Flask(__name__)
app.secret_key = "airline_secret_key"

# ---------------- MONGODB ----------------
client = MongoClient("mongodb://localhost:27017/")
db = client.flight_db

users = db.users
flights = db.flights
bookings = db.bookings
payments = db.payments


# ---------------- HOME ----------------
@app.route('/')
def index():
    return render_template("index.html", flights=flights.find())


# ---------------- REGISTER ----------------
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':

        name = request.form['name']
        email = request.form['email']
        password = request.form['password']

        if not name or not email or not password:
            flash("All fields are required!", "danger")
            return redirect('/register')

        if users.find_one({"email": email}):
            flash("Email already registered!", "danger")
            return redirect('/register')

        users.insert_one({
            "name": name,
            "email": email,
            "password": password,
            "role": "user"
        })

        flash("Registration successful!", "success")
        return redirect('/login')

    return render_template("register.html")


# ---------------- LOGIN ----------------
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':

        email = request.form['email']
        password = request.form['password']

        user = users.find_one({"email": email})

        if not user:
            flash("User not registered! Please register first.", "danger")
            return redirect('/login')

        if user['password'] != password:
            flash("Incorrect password!", "danger")
            return redirect('/login')

        session['email'] = user['email']
        session['role'] = user['role']

        flash("Login successful!", "success")

        return redirect('/admin' if user['role']=="admin" else '/user')

    return render_template("login.html")


# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')


# ---------------- USER DASHBOARD ----------------
@app.route('/user')
def user_dashboard():
    if session.get('role') != 'user':
        return redirect('/login')
    return render_template("user_dashboard.html", flights=flights.find())


# ---------------- PAYMENT PAGE ----------------
@app.route('/payment', methods=['POST'])
def payment():
    if 'email' not in session:
        return redirect('/login')

    session['flight_id'] = request.form['flight_id']
    session['class'] = request.form['class']
    session['travel_date'] = request.form['travel_date']
    session['travel_time'] = request.form['travel_time']

    return render_template("payment.html")


# ---------------- CONFIRM PAYMENT ----------------
@app.route('/confirm_payment', methods=['POST'])
def confirm_payment():

    if 'email' not in session:
        return redirect('/login')

    flight = flights.find_one({"_id": ObjectId(session['flight_id'])})

    if not flight or flight['seats'] <= 0:
        flash("Flight unavailable!", "danger")
        return redirect('/user')

    # Seat Allocation
    seat = f"{random.randint(1,30)}{random.choice(['A','B','C','D','E','F'])}"

    flights.update_one({"_id": flight['_id']}, {"$inc": {"seats": -1}})

    booking_data = {
        "user": session['email'],
        "flight": flight['name'],
        "source": flight['source'],
        "destination": flight['destination'],
        "class": session['class'],
        "seat": seat,
        "price": flight['price'],
        "travel_date": session['travel_date'],
        "travel_time": session['travel_time'],
        "booking_time": datetime.datetime.now()
    }

    booking_id = bookings.insert_one(booking_data).inserted_id

    payment_data = {
        "booking_id": booking_id,
        "user": session['email'],
        "amount": flight['price'],
        "payment_method": request.form.get("method", "UPI"),
        "transaction_id": "TXN" + str(random.randint(100000,999999)),
        "payment_status": "Success",
        "payment_date": datetime.datetime.now()
    }

    payments.insert_one(payment_data)

    flash("Booking Successful!", "success")
    return redirect('/my_bookings')


# ---------------- MY BOOKINGS ----------------
@app.route('/my_bookings')
def my_bookings():

    if 'email' not in session:
        return redirect('/login')

    data = list(bookings.find({"user": session['email']}))

    for b in data:
        pay = payments.find_one({"booking_id": b["_id"]})
        b["payment"] = pay if pay else {}

    return render_template("my_bookings.html", bookings=data)


# ---------------- PDF TICKET ----------------
@app.route('/ticket/<id>')
def ticket(id):

    b = bookings.find_one({"_id": ObjectId(id)})
    if not b:
        return "Booking not found"

    payment = payments.find_one({"booking_id": b["_id"]})

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)

    pdf.setFont("Helvetica-Bold",16)
    pdf.drawString(180,780,"AIRLINE E-TICKET")

    pdf.setFont("Helvetica",12)
    pdf.drawString(100,740,f"Passenger: {b.get('user','-')}")
    pdf.drawString(100,720,f"Flight: {b.get('flight','-')}")
    pdf.drawString(100,700,f"Route: {b.get('source','-')} → {b.get('destination','-')}")
    pdf.drawString(100,680,f"Seat: {b.get('seat','-')}")
    pdf.drawString(100,660,f"Class: {b.get('class','-')}")
    pdf.drawString(100,640,f"Price: ₹{b.get('price','-')}")
    pdf.drawString(100,620,f"Date: {b.get('travel_date','-')}")
    pdf.drawString(100,600,f"Time: {b.get('travel_time','-')}")

    if payment:
        pdf.drawString(100,580,f"Payment: {payment.get('payment_status','-')}")
        pdf.drawString(100,560,f"Txn ID: {payment.get('transaction_id','-')}")

    pdf.save()
    buffer.seek(0)

    return send_file(buffer, as_attachment=True, download_name="ticket.pdf")


# ---------------- ADMIN DASHBOARD ----------------
@app.route('/admin')
def admin_dashboard():

    if session.get('role') != 'admin':
        return redirect('/login')

    data = {
        "economy": bookings.count_documents({"class": "Economy"}),
        "business": bookings.count_documents({"class": "Business"}),
        "flights": {}
    }

    for f in flights.find():
        data["flights"][f.get("name","Unknown")] = bookings.count_documents({"flight": f.get("name")})

    total_revenue = sum([p.get("amount",0) for p in payments.find()])

    return render_template("admin_dashboard.html",
        total_users=users.count_documents({}),
        total_flights=flights.count_documents({}),
        total_bookings=bookings.count_documents({}),
        total_revenue=total_revenue,
        data=data
    )


# ---------------- MANAGE FLIGHTS ----------------
@app.route('/admin/flights', methods=['GET','POST'])
def manage_flights():

    if session.get('role') != 'admin':
        return redirect('/login')

    if request.method == 'POST':
        flights.insert_one({
    "name": request.form['name'],
    "source": request.form['source'],
    "destination": request.form['destination'],
    "price": int(request.form['price']),
    "seats": int(request.form['seats']),
    "image": request.form['image']
})

    return render_template("manage_flights.html", flights=flights.find())


# ---------------- DELETE FLIGHT ----------------
@app.route('/admin/delete_flight/<id>', methods=['POST'])
def delete_flight(id):

    if session.get('role') != 'admin':
        return redirect('/login')

    flights.delete_one({"_id": ObjectId(id)})
    flash("Flight deleted", "success")

    return redirect('/admin/flights')


# ---------------- MANAGE USERS ----------------
@app.route('/admin/users')
def manage_users():

    if session.get('role') != 'admin':
        return redirect('/login')

    return render_template("manage_users.html", users=users.find())


# ---------------- DELETE USER ----------------
@app.route('/admin/delete_user/<id>', methods=['POST'])
def delete_user(id):

    if session.get('role') != 'admin':
        return redirect('/login')

    users.delete_one({"_id": ObjectId(id)})
    flash("User deleted", "success")

    return redirect('/admin/users')


# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)