"""Seed the database with sample users, ideas, votes, and comments."""

import models
from datetime import datetime

SAMPLE_USERS = [
    ("alice", "password123"),
    ("bob", "password123"),
    ("carol", "password123"),
    ("dave", "password123"),
    ("eve", "password123"),
]

OPEN_IDEAS = [
    ("AI-powered meal planner for busy parents", "An app that learns family preferences and dietary restrictions, then auto-generates weekly meal plans and grocery lists. Integrates with Instacart for one-click ordering."),
    ("Peer-to-peer tool lending network", "A neighborhood platform where people lend power tools, camping gear, and specialty equipment instead of everyone buying their own."),
    ("Micro-learning for healthcare workers", "Bite-sized clinical update courses delivered via SMS for nurses in rural clinics with limited internet access."),
]

DISABILITY_IDEAS = [
    {
        "problem": "Blind and low-vision users struggle to navigate unfamiliar indoor spaces independently.",
        "solution": "A wearable haptic belt paired with smartphone LiDAR that gives directional pulses for obstacles and points of interest.",
        "target_audience": "Blind adults in urban environments who commute and visit new buildings regularly.",
        "why_them": "Indoor navigation is the #1 unmet mobility need in surveys; smartphone LiDAR is now mainstream.",
        "differentiation": "Unlike cane-only or guide-dog-dependent approaches, this provides continuous spatial awareness without requiring venue infrastructure.",
    },
    {
        "problem": "Deaf students miss real-time classroom discussions when captions lag or interpreters aren't available.",
        "solution": "Real-time collaborative note-taking app where peers flag key moments and AI summarizes discussion threads visually.",
        "target_audience": "Deaf and hard-of-hearing high school and college students in mainstream classrooms.",
        "why_them": "Hybrid learning post-pandemic means more async content but live discussion gaps persist.",
        "differentiation": "Combines peer support with AI summarization rather than relying solely on automated captions.",
    },
]


def seed():
    models.init_db()
    conn = models.get_db()

    existing = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    conn.close()
    if existing > 0:
        print("Database already has data. Skipping seed.")
        print("Delete ideas.db to re-seed.")
        return

    user_ids = []
    for username, password in SAMPLE_USERS:
        uid = models.create_user(username, password)
        user_ids.append(uid)
        print(f"  Created user: {username}")

    # Extra voters so alice can reach the 20-upvote active threshold
    for i in range(20):
        uid = models.create_user(f"voter{i}", "password123")
        user_ids.append(uid)

    alice_id = user_ids[0]
    recent = datetime.utcnow().isoformat()
    conn = models.get_db()
    conn.execute("UPDATE users SET last_active_at = ? WHERE id = ?", (recent, alice_id))
    conn.commit()
    conn.close()

    idea_ids = []
    for i, (title, body) in enumerate(OPEN_IDEAS):
        uid = user_ids[i % 5]  # first 5 sample users only
        iid = models.create_idea(uid, "open", title, body_text=body)
        idea_ids.append(iid)
        print(f"  Created open idea: {title[:50]}…")

    for i, fields in enumerate(DISABILITY_IDEAS):
        uid = user_ids[(i + 2) % 5]
        title = fields["problem"][:120]
        iid = models.create_idea(uid, "disability", title, **fields)
        idea_ids.append(iid)
        print(f"  Created disability idea: {title[:50]}…")

    alice_ideas = [iid for iid in idea_ids[:2]]  # alice's first two ideas

    vote_plan = [
        (user_ids[1], idea_ids[0], 1),
        (user_ids[2], idea_ids[0], 1),
        (user_ids[3], idea_ids[0], 1),
        (user_ids[4], idea_ids[0], 1),
        (user_ids[1], idea_ids[1], 1),
        (user_ids[2], idea_ids[1], -1),
        (user_ids[3], idea_ids[2], 1),
        (user_ids[0], idea_ids[3], 1),
        (user_ids[1], idea_ids[3], 1),
        (user_ids[2], idea_ids[3], 1),
        (user_ids[4], idea_ids[4], 1),
        (user_ids[0], idea_ids[4], 1),
        (user_ids[1], idea_ids[4], 1),
    ]
    for uid, iid, val in vote_plan:
        models.cast_vote(iid, uid, val)

    # 20 upvotes on alice's ideas from extra voters
    voter_idx = 5
    upvotes_needed = models.ACTIVE_USER_UPVOTE_THRESHOLD
    for iid in alice_ideas:
        while upvotes_needed > 0 and voter_idx < len(user_ids):
            models.cast_vote(iid, user_ids[voter_idx], 1)
            voter_idx += 1
            upvotes_needed -= 1

    comments = [
        (idea_ids[0], user_ids[1], "Love the grocery integration angle — that's the real friction point."),
        (idea_ids[0], user_ids[2], "Have you thought about allergy cross-contamination warnings?"),
        (idea_ids[3], user_ids[0], "LiDAR accuracy in bright sunlight might be a challenge worth addressing."),
        (idea_ids[4], user_ids[3], "This could work really well with existing note-taking workflows in universities."),
    ]
    for iid, uid, text in comments:
        models.add_comment(iid, uid, text)

    print("\nSeed complete! Log in with any sample user / password123")
    print("  e.g. alice / password123  (alice has 1.5× vote weight)")


if __name__ == "__main__":
    seed()
