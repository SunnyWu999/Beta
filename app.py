import os
import re
import json
import requests
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, jsonify, g,
)
import models

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("SECRET_KEY environment variable must be set")


@app.before_request
def before_request():
    g.user = None
    if "user_id" in session:
        g.user = models.get_user_by_id(session["user_id"])


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not g.user:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Login required"}), 401
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.url))
        return f(*args, **kwargs)
    return decorated


def build_idea_text(idea):
    if idea["prompt_type"] == "open":
        return idea["body_text"] or ""
    parts = []
    for label, key in [
        ("Problem", "problem"),
        ("Solution", "solution"),
        ("Target Audience", "target_audience"),
        ("Why Them", "why_them"),
        ("Differentiation", "differentiation"),
    ]:
        val = idea[key]
        if val:
            parts.append(f"{label}: {val}")
    return "\n\n".join(parts)


def call_anthropic_evaluation(idea):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None

    idea_text = build_idea_text(idea)
    prompt = f"""Evaluate this business idea. Assess: problem clarity, solution viability, target audience specificity, why-this-audience reasoning, and differentiation from existing solutions.

Return your response as JSON with exactly these keys:
- "score": a number from 1 to 10
- "feedback": 3-5 sentences of constructive feedback

Business idea:
{idea_text}"""

    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-sonnet-4-6",
                "max_tokens": 1024,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        content = resp.json()["content"][0]["text"]
        match = re.search(r"\{[\s\S]*\}", content)
        if match:
            data = json.loads(match.group())
            return float(data["score"]), data["feedback"]
        return None
    except Exception:
        return None


# --- Routes ---

@app.route("/")
def index():
    sort = request.args.get("sort", "new")
    if sort not in ("new", "top"):
        sort = "new"
    ideas = models.get_ideas(sort=sort)
    user_id = g.user["id"] if g.user else None
    idea_list = []
    for idea in ideas:
        d = dict(idea)
        d["excerpt"] = models.get_idea_excerpt(idea)
        d["user_vote"] = models.get_user_vote(idea["id"], user_id)
        idea_list.append(d)
    return render_template("index.html", ideas=idea_list, sort=sort)


@app.route("/submit", methods=["GET", "POST"])
@login_required
def submit():
    if request.method == "POST":
        prompt_type = request.form.get("prompt_type", "open")

        if prompt_type == "open":
            body = request.form.get("body_text", "").strip()
            if not body:
                flash("Please enter your business idea.", "error")
                return render_template("submit.html")
            title = body.split("\n")[0][:120]
            if len(title) < len(body.split("\n")[0]):
                title += "…"
            models.create_idea(g.user["id"], "open", title, body_text=body)
        else:
            problem = request.form.get("problem", "").strip()
            solution = request.form.get("solution", "").strip()
            target = request.form.get("target_audience", "").strip()
            why = request.form.get("why_them", "").strip()
            diff = request.form.get("differentiation", "").strip()
            if not all([problem, solution, target, why, diff]):
                flash("All 5 fields are required for a guided submission.", "error")
                return render_template("submit.html")
            title = problem[:120]
            if len(problem) > 120:
                title += "…"
            models.create_idea(
                g.user["id"], "disability", title,
                problem=problem, solution=solution,
                target_audience=target, why_them=why, differentiation=diff,
            )

        flash("Idea submitted successfully!", "success")
        return redirect(url_for("index"))

    return render_template("submit.html")


@app.route("/idea/<int:idea_id>")
def idea_detail(idea_id):
    idea = models.get_idea(idea_id)
    if not idea:
        flash("Idea not found.", "error")
        return redirect(url_for("index"))
    score, vote_count = models.get_idea_score(idea_id)
    user_vote = models.get_user_vote(idea_id, g.user["id"] if g.user else None)
    comments = models.get_comments(idea_id)
    evaluation = models.get_evaluation(idea_id)
    return render_template(
        "idea_detail.html",
        idea=idea, score=score, vote_count=vote_count,
        user_vote=user_vote, comments=comments, evaluation=evaluation,
    )


@app.route("/leaderboard")
def leaderboard():
    ideas = models.get_leaderboard()
    return render_template("leaderboard.html", ideas=ideas)


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not username or len(username) < 3:
            flash("Username must be at least 3 characters.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        elif len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
        else:
            user_id = models.create_user(username, password)
            if user_id:
                session["user_id"] = user_id
                flash("Account created! Welcome.", "success")
                return redirect(url_for("index"))
            flash("Username already taken.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = models.verify_user(username, password)
        if user:
            session["user_id"] = user["id"]
            models.touch_user(user["id"])
            flash(f"Welcome back, {username}!", "success")
            next_url = request.args.get("next") or url_for("index")
            return redirect(next_url)
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


@app.route("/profile/<username>")
def profile(username):
    user = models.get_user_by_username(username)
    if not user:
        flash("User not found.", "error")
        return redirect(url_for("index"))
    ideas = models.get_user_ideas(user["id"])
    status = models.get_user_status(user["id"])
    return render_template("profile.html", profile_user=user, ideas=ideas, status=status)


# --- API ---

@app.route("/api/vote/<int:idea_id>", methods=["POST"])
@login_required
def api_vote(idea_id):
    idea = models.get_idea(idea_id)
    if not idea:
        return jsonify({"error": "Idea not found"}), 404

    data = request.get_json(silent=True) or {}
    vote_value = data.get("vote_value")
    if vote_value not in (1, -1, 0):
        return jsonify({"error": "Invalid vote"}), 400

    current = models.get_user_vote(idea_id, g.user["id"])
    if current and current["vote_value"] == vote_value:
        vote_value = 0

    score, vote_count = models.cast_vote(idea_id, g.user["id"], vote_value)
    user_vote = models.get_user_vote(idea_id, g.user["id"])
    return jsonify({
        "score": score,
        "vote_count": vote_count,
        "user_vote": user_vote["vote_value"] if user_vote else 0,
    })


@app.route("/api/comment/<int:idea_id>", methods=["POST"])
@login_required
def api_comment(idea_id):
    idea = models.get_idea(idea_id)
    if not idea:
        return jsonify({"error": "Idea not found"}), 404

    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "Comment cannot be empty"}), 400

    parent_id = data.get("parent_id")
    comment = models.add_comment(idea_id, g.user["id"], text, parent_id)
    return jsonify({
        "id": comment["id"],
        "text": comment["text"],
        "author": comment["author"],
        "created_at": comment["created_at"],
        "parent_comment_id": comment["parent_comment_id"],
    })


@app.route("/idea/<int:idea_id>/evaluate", methods=["POST"])
@login_required
def evaluate_idea(idea_id):
    idea = models.get_idea(idea_id)
    if not idea:
        flash("Idea not found.", "error")
        return redirect(url_for("index"))

    re_evaluate = request.form.get("re_evaluate") == "1"
    existing = models.get_evaluation(idea_id)

    if existing and not re_evaluate:
        return redirect(url_for("idea_detail", idea_id=idea_id))

    if not os.environ.get("ANTHROPIC_API_KEY"):
        flash("Evaluation is not configured yet. Set ANTHROPIC_API_KEY to enable AI evaluations.", "warning")
        return redirect(url_for("idea_detail", idea_id=idea_id))

    if re_evaluate:
        models.delete_evaluations(idea_id)

    result = call_anthropic_evaluation(idea)
    if result:
        score, feedback = result
        models.save_evaluation(idea_id, score, feedback)
        flash("Evaluation complete!", "success")
    else:
        flash("Could not generate evaluation. Please try again later.", "error")

    return redirect(url_for("idea_detail", idea_id=idea_id))


@app.context_processor
def inject_globals():
    status = models.get_user_status(g.user["id"]) if g.user else None
    return {
        "current_user": g.user,
        "user_status": status,
        "ACTIVE_USER_UPVOTE_THRESHOLD": models.ACTIVE_USER_UPVOTE_THRESHOLD,
        "ACTIVE_USER_DAYS": models.ACTIVE_USER_DAYS,
    }


if __name__ == "__main__":
    models.init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=True, host="0.0.0.0", port=port)
