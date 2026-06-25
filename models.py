import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash

DATABASE = "ideas.db"

# --- Configurable thresholds ---
ACTIVE_USER_UPVOTE_THRESHOLD = 20
ACTIVE_USER_DAYS = 7
VOTE_WEIGHT_ACTIVE = 1.5
VOTE_WEIGHT_DEFAULT = 1.0


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_active_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ideas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            prompt_type TEXT NOT NULL CHECK(prompt_type IN ('open', 'disability')),
            title TEXT NOT NULL,
            body_text TEXT,
            problem TEXT,
            solution TEXT,
            target_audience TEXT,
            why_them TEXT,
            differentiation TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            idea_id INTEGER NOT NULL REFERENCES ideas(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            vote_value INTEGER NOT NULL CHECK(vote_value IN (-1, 1)),
            weight REAL NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(idea_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            idea_id INTEGER NOT NULL REFERENCES ideas(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            parent_comment_id INTEGER REFERENCES comments(id)
        );

        CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            idea_id INTEGER NOT NULL REFERENCES ideas(id),
            score REAL NOT NULL,
            feedback_text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """)
    conn.commit()
    conn.close()


TABLES = ("users", "ideas", "votes", "comments", "evaluations")


def database_is_empty():
    """Return True only if every table has zero rows."""
    conn = get_db()
    try:
        for table in TABLES:
            count = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
            if count > 0:
                return False
        return True
    finally:
        conn.close()


def now_iso():
    return datetime.utcnow().isoformat()


# --- Users ---

def create_user(username, password):
    conn = get_db()
    ts = now_iso()
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash, created_at, last_active_at) VALUES (?, ?, ?, ?)",
            (username, generate_password_hash(password), ts, ts),
        )
        conn.commit()
        user_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return user_id
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def get_user_by_username(username):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return row


def get_user_by_id(user_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return row


def verify_user(username, password):
    user = get_user_by_username(username)
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None


def touch_user(user_id):
    conn = get_db()
    conn.execute(
        "UPDATE users SET last_active_at = ? WHERE id = ?",
        (now_iso(), user_id),
    )
    conn.commit()
    conn.close()


def get_user_upvotes_received(user_id):
    conn = get_db()
    row = conn.execute("""
        SELECT COUNT(*) AS total
        FROM ideas i
        JOIN votes v ON v.idea_id = i.id AND v.vote_value = 1
        WHERE i.user_id = ?
    """, (user_id,)).fetchone()
    conn.close()
    return row["total"] if row else 0


def is_user_active_and_well_received(user):
    cutoff = datetime.utcnow() - timedelta(days=ACTIVE_USER_DAYS)
    last_active = datetime.fromisoformat(user["last_active_at"])
    upvotes = get_user_upvotes_received(user["id"])
    return last_active >= cutoff and upvotes >= ACTIVE_USER_UPVOTE_THRESHOLD


def get_vote_weight_for_user(user_id):
    user = get_user_by_id(user_id)
    if user and is_user_active_and_well_received(user):
        return VOTE_WEIGHT_ACTIVE
    return VOTE_WEIGHT_DEFAULT


def get_user_status(user_id):
    user = get_user_by_id(user_id)
    if not user:
        return {"active": False, "weight": VOTE_WEIGHT_DEFAULT, "upvotes": 0}
    upvotes = get_user_upvotes_received(user_id)
    active = is_user_active_and_well_received(user)
    return {
        "active": active,
        "weight": VOTE_WEIGHT_ACTIVE if active else VOTE_WEIGHT_DEFAULT,
        "upvotes": upvotes,
    }


# --- Ideas ---

def create_idea(user_id, prompt_type, title, body_text=None, problem=None,
                solution=None, target_audience=None, why_them=None, differentiation=None):
    conn = get_db()
    ts = now_iso()
    conn.execute("""
        INSERT INTO ideas (user_id, prompt_type, title, body_text, problem, solution,
                           target_audience, why_them, differentiation, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (user_id, prompt_type, title, body_text, problem, solution,
          target_audience, why_them, differentiation, ts))
    conn.commit()
    idea_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    touch_user(user_id)
    return idea_id


def get_idea(idea_id):
    conn = get_db()
    row = conn.execute("""
        SELECT i.*, u.username AS author
        FROM ideas i JOIN users u ON u.id = i.user_id
        WHERE i.id = ?
    """, (idea_id,)).fetchone()
    conn.close()
    return row


def get_ideas(sort="new"):
    conn = get_db()
    if sort == "top":
        rows = conn.execute("""
            SELECT i.*, u.username AS author,
                   COALESCE(SUM(v.vote_value * v.weight), 0) AS score,
                   COUNT(DISTINCT c.id) AS comment_count
            FROM ideas i
            JOIN users u ON u.id = i.user_id
            LEFT JOIN votes v ON v.idea_id = i.id
            LEFT JOIN comments c ON c.idea_id = i.id
            GROUP BY i.id
            ORDER BY score DESC, i.created_at DESC
        """).fetchall()
    else:
        rows = conn.execute("""
            SELECT i.*, u.username AS author,
                   COALESCE(SUM(v.vote_value * v.weight), 0) AS score,
                   COUNT(DISTINCT c.id) AS comment_count
            FROM ideas i
            JOIN users u ON u.id = i.user_id
            LEFT JOIN votes v ON v.idea_id = i.id
            LEFT JOIN comments c ON c.idea_id = i.id
            GROUP BY i.id
            ORDER BY i.created_at DESC
        """).fetchall()
    conn.close()
    return rows


def get_leaderboard():
    conn = get_db()
    rows = conn.execute("""
        SELECT i.id, i.title, u.username AS author,
               COALESCE(SUM(v.vote_value * v.weight), 0) AS score,
               COUNT(v.id) AS vote_count
        FROM ideas i
        JOIN users u ON u.id = i.user_id
        LEFT JOIN votes v ON v.idea_id = i.id
        GROUP BY i.id
        ORDER BY score DESC, i.created_at DESC
    """).fetchall()
    conn.close()
    return rows


def get_user_ideas(user_id):
    conn = get_db()
    rows = conn.execute("""
        SELECT i.*,
               COALESCE(SUM(v.vote_value * v.weight), 0) AS score,
               COUNT(DISTINCT c.id) AS comment_count
        FROM ideas i
        LEFT JOIN votes v ON v.idea_id = i.id
        LEFT JOIN comments c ON c.idea_id = i.id
        WHERE i.user_id = ?
        GROUP BY i.id
        ORDER BY i.created_at DESC
    """, (user_id,)).fetchall()
    conn.close()
    return rows


def get_idea_score(idea_id):
    conn = get_db()
    row = conn.execute("""
        SELECT COALESCE(SUM(vote_value * weight), 0) AS score,
               COUNT(*) AS vote_count
        FROM votes WHERE idea_id = ?
    """, (idea_id,)).fetchone()
    conn.close()
    return row["score"], row["vote_count"]


def get_idea_excerpt(idea, max_len=160):
    if idea["prompt_type"] == "open":
        text = idea["body_text"] or ""
    else:
        text = idea["problem"] or idea["solution"] or ""
    text = text.replace("\n", " ").strip()
    if len(text) > max_len:
        return text[:max_len] + "…"
    return text


# --- Votes ---

def get_user_vote(idea_id, user_id):
    if not user_id:
        return None
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM votes WHERE idea_id = ? AND user_id = ?",
        (idea_id, user_id),
    ).fetchone()
    conn.close()
    return row


def cast_vote(idea_id, user_id, vote_value):
    """vote_value: 1, -1, or 0 to remove."""
    conn = get_db()
    weight = get_vote_weight_for_user(user_id)
    ts = now_iso()

    if vote_value == 0:
        conn.execute("DELETE FROM votes WHERE idea_id = ? AND user_id = ?", (idea_id, user_id))
    else:
        existing = conn.execute(
            "SELECT id FROM votes WHERE idea_id = ? AND user_id = ?",
            (idea_id, user_id),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE votes SET vote_value = ?, weight = ?, created_at = ? WHERE id = ?",
                (vote_value, weight, ts, existing["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO votes (idea_id, user_id, vote_value, weight, created_at) VALUES (?, ?, ?, ?, ?)",
                (idea_id, user_id, vote_value, weight, ts),
            )
    conn.commit()
    score, vote_count = get_idea_score(idea_id)
    conn.close()
    touch_user(user_id)
    return score, vote_count


# --- Comments ---

def get_comments(idea_id):
    conn = get_db()
    rows = conn.execute("""
        SELECT c.*, u.username AS author
        FROM comments c JOIN users u ON u.id = c.user_id
        WHERE c.idea_id = ?
        ORDER BY c.created_at ASC
    """, (idea_id,)).fetchall()
    conn.close()
    return rows


def add_comment(idea_id, user_id, text, parent_comment_id=None):
    conn = get_db()
    ts = now_iso()
    conn.execute(
        "INSERT INTO comments (idea_id, user_id, text, created_at, parent_comment_id) VALUES (?, ?, ?, ?, ?)",
        (idea_id, user_id, text, ts, parent_comment_id),
    )
    conn.commit()
    comment_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    row = conn.execute("""
        SELECT c.*, u.username AS author
        FROM comments c JOIN users u ON u.id = c.user_id
        WHERE c.id = ?
    """, (comment_id,)).fetchone()
    conn.close()
    touch_user(user_id)
    return row


def get_comment_count(idea_id):
    conn = get_db()
    row = conn.execute("SELECT COUNT(*) AS cnt FROM comments WHERE idea_id = ?", (idea_id,)).fetchone()
    conn.close()
    return row["cnt"]


# --- Evaluations ---

def get_evaluation(idea_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM evaluations WHERE idea_id = ? ORDER BY created_at DESC LIMIT 1",
        (idea_id,),
    ).fetchone()
    conn.close()
    return row


def save_evaluation(idea_id, score, feedback_text):
    conn = get_db()
    ts = now_iso()
    conn.execute(
        "INSERT INTO evaluations (idea_id, score, feedback_text, created_at) VALUES (?, ?, ?, ?)",
        (idea_id, score, feedback_text, ts),
    )
    conn.commit()
    eval_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    row = conn.execute("SELECT * FROM evaluations WHERE id = ?", (eval_id,)).fetchone()
    conn.close()
    return row


def delete_evaluations(idea_id):
    conn = get_db()
    conn.execute("DELETE FROM evaluations WHERE idea_id = ?", (idea_id,))
    conn.commit()
    conn.close()
