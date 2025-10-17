# chat.py - Complete Chat App with Admin Panel & Study Tracker
import sqlite3
import datetime
import re
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_socketio import SocketIO, emit
import hashlib

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your_secret_key_here'
socketio = SocketIO(app)

# Initialize SQLite Database
def init_db():
    conn = sqlite3.connect('chat_app.db', check_same_thread=False)
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            is_admin BOOLEAN DEFAULT FALSE,
            is_banned BOOLEAN DEFAULT FALSE,
            ban_reason TEXT,
            ban_until DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Messages table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            message TEXT,
            is_deleted BOOLEAN DEFAULT FALSE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    
    # Study progress table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS study_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            subject TEXT,
            hours_studied REAL,
            topics_covered TEXT,
            date_studied DATE DEFAULT CURRENT_DATE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')
    
    # Create default admin user
    cursor.execute("SELECT * FROM users WHERE username = 'admin'")
    if not cursor.fetchone():
        admin_password = hashlib.md5('admin123'.encode()).hexdigest()
        cursor.execute(
            "INSERT INTO users (username, password, is_admin) VALUES (?, ?, ?)",
            ('admin', admin_password, True)
        )
    
    conn.commit()
    conn.close()

# Profanity Filter Class
class ProfanityFilter:
    def __init__(self):
        self.bad_words = [
            'mc', 'bc', 'chod', 'lund', 'gandu', 'bhosda', 'madarchod', 'behenchod',
            'chutiya', 'randi', 'kutta', 'kutti', 'saala', 'saali', 'gaali', 'gali',
            'fuck', 'shit', 'asshole', 'bitch', 'bastard', 'dick', 'pussy'
        ]
        
        # Add variations
        self.bad_words_variations = []
        for word in self.bad_words:
            self.bad_words_variations.extend([
                word,
                word.upper(),
                word.capitalize(),
                word.replace('a', '4').replace('e', '3').replace('i', '1').replace('o', '0'),
                word.replace('a', '@').replace('s', '$')
            ])
    
    def contains_profanity(self, text):
        text_lower = text.lower()
        for word in self.bad_words_variations:
            if word.lower() in text_lower:
                # Check if it's part of a larger word
                pattern = r'\b' + re.escape(word.lower()) + r'\b'
                if re.search(pattern, text_lower):
                    return True
        return False
    
    def filter_message(self, text):
        if self.contains_profanity(text):
            return "*** MESSAGE BLOCKED - Contains inappropriate language ***"
        return text

# Initialize database and profanity filter
init_db()
profanity_filter = ProfanityFilter()

# Utility Functions
def get_db_connection():
    conn = sqlite3.connect('chat_app.db', check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()

def is_user_banned(username):
    conn = get_db_connection()
    user = conn.execute(
        'SELECT is_banned, ban_until FROM users WHERE username = ?',
        (username,)
    ).fetchone()
    conn.close()
    
    if user and user['is_banned']:
        if user['ban_until']:
            ban_until = datetime.datetime.strptime(user['ban_until'], '%Y-%m-%d %H:%M:%S')
            if ban_until > datetime.datetime.now():
                return True
            else:
                # Unban if ban period is over
                conn = get_db_connection()
                conn.execute(
                    'UPDATE users SET is_banned = FALSE, ban_reason = NULL, ban_until = NULL WHERE username = ?',
                    (username,)
                )
                conn.commit()
                conn.close()
                return False
        return True
    return False

# Routes
@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('login'))
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = hash_password(request.form['password'])
        
        conn = get_db_connection()
        user = conn.execute(
            'SELECT * FROM users WHERE username = ? AND password = ?',
            (username, password)
        ).fetchone()
        conn.close()
        
        if user:
            if is_user_banned(username):
                return "Your account is banned. Please contact admin."
            session['username'] = username
            session['user_id'] = user['id']
            session['is_admin'] = user['is_admin']
            return redirect(url_for('index'))
        else:
            return "Invalid credentials!"
    
    return '''
        <form method="post">
            <h2>Login</h2>
            <input type="text" name="username" placeholder="Username" required><br>
            <input type="password" name="password" placeholder="Password" required><br>
            <button type="submit">Login</button>
        </form>
        <p>Default admin: admin / admin123</p>
        <a href="/register">Register</a>
    '''

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = hash_password(request.form['password'])
        
        conn = get_db_connection()
        try:
            conn.execute(
                'INSERT INTO users (username, password) VALUES (?, ?)',
                (username, password)
            )
            conn.commit()
            conn.close()
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            conn.close()
            return "Username already exists!"
    
    return '''
        <form method="post">
            <h2>Register</h2>
            <input type="text" name="username" placeholder="Username" required><br>
            <input type="password" name="password" placeholder="Password" required><br>
            <button type="submit">Register</button>
        </form>
        <a href="/login">Login</a>
    '''

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/admin')
def admin_panel():
    if 'username' not in session or not session.get('is_admin'):
        return "Access Denied"
    
    conn = get_db_connection()
    
    # Get all users
    users = conn.execute('SELECT * FROM users').fetchall()
    
    # Get all messages
    messages = conn.execute('''
        SELECT m.*, u.username 
        FROM messages m 
        JOIN users u ON m.user_id = u.id 
        ORDER BY m.created_at DESC
    ''').fetchall()
    
    # Get study progress summary
    study_stats = conn.execute('''
        SELECT u.username, SUM(sp.hours_studied) as total_hours, COUNT(sp.id) as sessions
        FROM study_progress sp
        JOIN users u ON sp.user_id = u.id
        GROUP BY u.username
    ''').fetchall()
    
    conn.close()
    
    return render_template('admin_panel.html', 
                         users=users, 
                         messages=messages, 
                         study_stats=study_stats)

@app.route('/study_tracker')
def study_tracker():
    if 'username' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    user_progress = conn.execute('''
        SELECT * FROM study_progress 
        WHERE user_id = ? 
        ORDER BY date_studied DESC
    ''', (session['user_id'],)).fetchall()
    
    total_hours = conn.execute('''
        SELECT SUM(hours_studied) as total FROM study_progress WHERE user_id = ?
    ''', (session['user_id'],)).fetchone()['total'] or 0
    
    conn.close()
    
    return render_template('study_tracker.html', 
                         progress=user_progress, 
                         total_hours=total_hours)

# API Routes
@app.route('/api/ban_user', methods=['POST'])
def ban_user():
    if not session.get('is_admin'):
        return jsonify({'error': 'Access denied'}), 403
    
    username = request.json.get('username')
    reason = request.json.get('reason', 'Violation of chat rules')
    hours = request.json.get('hours', 24)
    
    ban_until = datetime.datetime.now() + datetime.timedelta(hours=hours)
    
    conn = get_db_connection()
    conn.execute(
        'UPDATE users SET is_banned = TRUE, ban_reason = ?, ban_until = ? WHERE username = ?',
        (reason, ban_until.strftime('%Y-%m-%d %H:%M:%S'), username)
    )
    conn.commit()
    conn.close()
    
    return jsonify({'message': f'User {username} banned for {hours} hours'})

@app.route('/api/unban_user', methods=['POST'])
def unban_user():
    if not session.get('is_admin'):
        return jsonify({'error': 'Access denied'}), 403
    
    username = request.json.get('username')
    
    conn = get_db_connection()
    conn.execute(
        'UPDATE users SET is_banned = FALSE, ban_reason = NULL, ban_until = NULL WHERE username = ?',
        (username,)
    )
    conn.commit()
    conn.close()
    
    return jsonify({'message': f'User {username} unbanned'})

@app.route('/api/delete_message', methods=['POST'])
def delete_message():
    if not session.get('is_admin'):
        return jsonify({'error': 'Access denied'}), 403
    
    message_id = request.json.get('message_id')
    
    conn = get_db_connection()
    conn.execute('UPDATE messages SET is_deleted = TRUE WHERE id = ?', (message_id,))
    conn.commit()
    conn.close()
    
    return jsonify({'message': 'Message deleted'})

@app.route('/api/add_study_session', methods=['POST'])
def add_study_session():
    if 'username' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    subject = request.json.get('subject')
    hours = request.json.get('hours')
    topics = request.json.get('topics', '')
    
    conn = get_db_connection()
    conn.execute(
        'INSERT INTO study_progress (user_id, subject, hours_studied, topics_covered) VALUES (?, ?, ?, ?)',
        (session['user_id'], subject, hours, topics)
    )
    conn.commit()
    conn.close()
    
    return jsonify({'message': 'Study session added'})

# SocketIO Events
@socketio.on('send_message')
def handle_send_message(data):
    if 'username' not in session:
        return
    
    if is_user_banned(session['username']):
        emit('message_error', {'error': 'You are banned from chatting'})
        return
    
    message = data['message']
    
    # Filter profanity
    filtered_message = profanity_filter.filter_message(message)
    
    # Save to database
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO messages (user_id, username, message) VALUES (?, ?, ?)',
        (session['user_id'], session['username'], filtered_message)
    )
    message_id = cursor.lastrowid
    conn.commit()
    
    # Broadcast message
    emit('new_message', {
        'id': message_id,
        'username': session['username'],
        'message': filtered_message,
        'timestamp': datetime.datetime.now().strftime('%H:%M:%S')
    }, broadcast=True)
    
    conn.close()

@socketio.on('request_messages')
def handle_request_messages():
    conn = get_db_connection()
    messages = conn.execute('''
        SELECT m.id, m.username, m.message, m.created_at 
        FROM messages m 
        WHERE m.is_deleted = FALSE 
        ORDER BY m.created_at DESC 
        LIMIT 50
    ''').fetchall()
    conn.close()
    
    emit('load_messages', [dict(msg) for msg in messages])

# HTML Templates
@app.route('/templates/<template_name>')
def serve_template(template_name):
    templates = {
        'index.html': '''
<!DOCTYPE html>
<html>
<head>
    <title>Chat App</title>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.0.1/socket.io.js"></script>
    <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; }
        .chat-container { max-width: 800px; margin: 0 auto; }
        .messages { height: 400px; border: 1px solid #ccc; overflow-y: scroll; padding: 10px; margin-bottom: 10px; }
        .message { margin: 5px 0; padding: 5px; border-bottom: 1px solid #eee; }
        .username { font-weight: bold; color: #007bff; }
        .admin-panel { background: #f8f9fa; padding: 10px; margin: 10px 0; }
        .nav { margin: 10px 0; }
        .nav a { margin-right: 15px; text-decoration: none; color: #007bff; }
    </style>
</head>
<body>
    <div class="chat-container">
        <div class="nav">
            <h2>Welcome, {{ session.username }}{% if session.is_admin %} (Admin){% endif %}</h2>
            <a href="/study_tracker">Study Tracker</a>
            {% if session.is_admin %}<a href="/admin">Admin Panel</a>{% endif %}
            <a href="/logout">Logout</a>
        </div>
        
        <div id="messages" class="messages"></div>
        
        <div>
            <input type="text" id="messageInput" placeholder="Type your message..." style="width: 70%;">
            <button onclick="sendMessage()">Send</button>
        </div>
        
        {% if session.is_admin %}
        <div class="admin-panel">
            <h3>Admin Quick Actions</h3>
            <input type="text" id="banUsername" placeholder="Username to ban">
            <input type="text" id="banReason" placeholder="Reason">
            <button onclick="banUser()">Ban User</button>
        </div>
        {% endif %}
    </div>

    <script>
        var socket = io();
        
        socket.on('connect', function() {
            socket.emit('request_messages');
        });
        
        socket.on('load_messages', function(messages) {
            $('#messages').empty();
            messages.reverse().forEach(function(msg) {
                addMessage(msg);
            });
        });
        
        socket.on('new_message', function(msg) {
            addMessage(msg);
            $('#messages').scrollTop($('#messages')[0].scrollHeight);
        });
        
        socket.on('message_error', function(data) {
            alert(data.error);
        });
        
        function addMessage(msg) {
            $('#messages').append(
                '<div class="message">' +
                '<span class="username">' + msg.username + ':</span> ' +
                msg.message +
                '<small style="color: #666; margin-left: 10px;">' + msg.timestamp + '</small>' +
                '</div>'
            );
        }
        
        function sendMessage() {
            var message = $('#messageInput').val();
            if (message.trim() !== '') {
                socket.emit('send_message', {message: message});
                $('#messageInput').val('');
            }
        }
        
        $('#messageInput').keypress(function(e) {
            if (e.which == 13) {
                sendMessage();
            }
        });
        
        {% if session.is_admin %}
        function banUser() {
            var username = $('#banUsername').val();
            var reason = $('#banReason').val();
            if (username) {
                $.post('/api/ban_user', {
                    username: username,
                    reason: reason,
                    hours: 24
                }, function(response) {
                    alert(response.message);
                    $('#banUsername').val('');
                    $('#banReason').val('');
                });
            }
        }
        {% endif %}
        
        // Auto-scroll to bottom
        $('#messages').scrollTop($('#messages')[0].scrollHeight);
    </script>
</body>
</html>
        ''',
        
        'admin_panel.html': '''
<!DOCTYPE html>
<html>
<head>
    <title>Admin Panel</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; }
        .section { margin: 20px 0; padding: 15px; border: 1px solid #ddd; }
        table { width: 100%; border-collapse: collapse; }
        th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
        th { background-color: #f2f2f2; }
        .banned { background-color: #ffebee; }
        .admin { background-color: #e8f5e8; }
        .nav a { margin-right: 15px; text-decoration: none; color: #007bff; }
    </style>
</head>
<body>
    <div class="nav">
        <h1>Admin Panel</h1>
        <a href="/">Chat</a>
        <a href="/study_tracker">Study Tracker</a>
        <a href="/logout">Logout</a>
    </div>
    
    <div class="section">
        <h2>User Management</h2>
        <table>
            <tr>
                <th>ID</th>
                <th>Username</th>
                <th>Status</th>
                <th>Registered</th>
                <th>Actions</th>
            </tr>
            {% for user in users %}
            <tr class="{% if user.is_banned %}banned{% endif %}{% if user.is_admin %} admin{% endif %}">
                <td>{{ user.id }}</td>
                <td>{{ user.username }}{% if user.is_admin %} (Admin){% endif %}</td>
                <td>
                    {% if user.is_banned %}
                    Banned{% if user.ban_reason %} - {{ user.ban_reason }}{% endif %}
                    {% if user.ban_until %} until {{ user.ban_until }}{% endif %}
                    {% else %}
                    Active
                    {% endif %}
                </td>
                <td>{{ user.created_at }}</td>
                <td>
                    {% if not user.is_admin %}
                        {% if user.is_banned %}
                        <button onclick="unbanUser('{{ user.username }}')">Unban</button>
                        {% else %}
                        <button onclick="banUser('{{ user.username }}')">Ban</button>
                        {% endif %}
                    {% endif %}
                </td>
            </tr>
            {% endfor %}
        </table>
    </div>
    
    <div class="section">
        <h2>Message Management</h2>
        <table>
            <tr>
                <th>ID</th>
                <th>User</th>
                <th>Message</th>
                <th>Time</th>
                <th>Actions</th>
            </tr>
            {% for msg in messages %}
            <tr>
                <td>{{ msg.id }}</td>
                <td>{{ msg.username }}</td>
                <td>{% if msg.is_deleted %}<del>{{ msg.message }}</del>{% else %}{{ msg.message }}{% endif %}</td>
                <td>{{ msg.created_at }}</td>
                <td>
                    {% if not msg.is_deleted %}
                    <button onclick="deleteMessage({{ msg.id }})">Delete</button>
                    {% else %}
                    Deleted
                    {% endif %}
                </td>
            </tr>
            {% endfor %}
        </table>
    </div>
    
    <div class="section">
        <h2>Study Progress Summary</h2>
        <table>
            <tr>
                <th>User</th>
                <th>Total Hours</th>
                <th>Study Sessions</th>
            </tr>
            {% for stat in study_stats %}
            <tr>
                <td>{{ stat.username }}</td>
                <td>{{ stat.total_hours }}</td>
                <td>{{ stat.sessions }}</td>
            </tr>
            {% endfor %}
        </table>
    </div>

    <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
    <script>
        function banUser(username) {
            var reason = prompt("Enter ban reason:");
            var hours = prompt("Ban duration in hours:", "24");
            if (reason !== null) {
                $.post('/api/ban_user', {
                    username: username,
                    reason: reason,
                    hours: hours
                }, function(response) {
                    alert(response.message);
                    location.reload();
                });
            }
        }
        
        function unbanUser(username) {
            $.post('/api/unban_user', {
                username: username
            }, function(response) {
                alert(response.message);
                location.reload();
            });
        }
        
        function deleteMessage(messageId) {
            $.post('/api/delete_message', {
                message_id: messageId
            }, function(response) {
                alert(response.message);
                location.reload();
            });
        }
    </script>
</body>
</html>
        ''',
        
        'study_tracker.html': '''
<!DOCTYPE html>
<html>
<head>
    <title>Study Tracker</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; }
        .section { margin: 20px 0; padding: 15px; border: 1px solid #ddd; }
        table { width: 100%; border-collapse: collapse; }
        th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
        th { background-color: #f2f2f2; }
        .nav a { margin-right: 15px; text-decoration: none; color: #007bff; }
        .form-group { margin: 10px 0; }
    </style>
</head>
<body>
    <div class="nav">
        <h1>Study Progress Tracker</h1>
        <a href="/">Chat</a>
        {% if session.is_admin %}<a href="/admin">Admin Panel</a>{% endif %}
        <a href="/logout">Logout</a>
    </div>
    
    <div class="section">
        <h2>Add Study Session</h2>
        <div class="form-group">
            <input type="text" id="subject" placeholder="Subject" required>
        </div>
        <div class="form-group">
            <input type="number" id="hours" placeholder="Hours studied" step="0.1" min="0.1" required>
        </div>
        <div class="form-group">
            <textarea id="topics" placeholder="Topics covered"></textarea>
        </div>
        <button onclick="addStudySession()">Add Session</button>
    </div>
    
    <div class="section">
        <h2>Study Summary</h2>
        <p><strong>Total Hours Studied: {{ total_hours }}</strong></p>
    </div>
    
    <div class="section">
        <h2>Study History</h2>
        <table>
            <tr>
                <th>Date</th>
                <th>Subject</th>
                <th>Hours</th>
                <th>Topics</th>
            </tr>
            {% for session in progress %}
            <tr>
                <td>{{ session.date_studied }}</td>
                <td>{{ session.subject }}</td>
                <td>{{ session.hours_studied }}</td>
                <td>{{ session.topics_covered }}</td>
            </tr>
            {% endfor %}
        </table>
    </div>

    <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
    <script>
        function addStudySession() {
            var subject = $('#subject').val();
            var hours = $('#hours').val();
            var topics = $('#topics').val();
            
            if (subject && hours) {
                $.post('/api/add_study_session', {
                    subject: subject,
                    hours: parseFloat(hours),
                    topics: topics
                }, function(response) {
                    alert(response.message);
                    location.reload();
                });
            } else {
                alert('Please fill subject and hours');
            }
        }
    </script>
</body>
</html>
        '''
    }
    
    return templates.get(template_name, 'Template not found')

if __name__ == '__main__':
    print("Starting Chat Application...")
    print("Access the app at: http://localhost:5000")
    print("Default admin login: admin / admin123")
    socketio.run(app, debug=True, host='0.0.0.0', port=5000)
