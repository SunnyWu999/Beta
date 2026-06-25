document.addEventListener('DOMContentLoaded', () => {
  initVoting();
  initComments();
});

function initVoting() {
  document.querySelectorAll('.idea-card[data-idea-id], .idea-detail[data-idea-id]').forEach(container => {
    const ideaId = container.dataset.ideaId;
    container.querySelectorAll('.vote-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const voteValue = parseInt(btn.dataset.vote, 10);
        try {
          const resp = await fetch(`/api/vote/${ideaId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ vote_value: voteValue }),
          });
          if (resp.status === 401 || resp.redirected) {
            window.location.href = '/login?next=' + encodeURIComponent(window.location.pathname);
            return;
          }
          const data = await resp.json();
          if (data.error) return;

          const scoreEl = container.querySelector('.vote-score');
          if (scoreEl) scoreEl.textContent = parseFloat(data.score).toFixed(1);

          container.querySelectorAll('.vote-btn').forEach(b => b.classList.remove('active'));
          if (data.user_vote === 1) {
            container.querySelector('.vote-btn.upvote')?.classList.add('active');
          } else if (data.user_vote === -1) {
            container.querySelector('.vote-btn.downvote')?.classList.add('active');
          }
        } catch (e) {
          console.error('Vote failed', e);
        }
      });
    });
  });
}

function initComments() {
  const form = document.getElementById('comment-form');
  if (!form) return;

  const ideaContainer = document.querySelector('.idea-detail[data-idea-id]');
  if (!ideaContainer) return;
  const ideaId = ideaContainer.dataset.ideaId;

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const textarea = document.getElementById('comment-text');
    const text = textarea.value.trim();
    if (!text) return;

    try {
      const resp = await fetch(`/api/comment/${ideaId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      });
      if (resp.status === 401) {
        window.location.href = '/login?next=' + encodeURIComponent(window.location.pathname);
        return;
      }
      const data = await resp.json();
      if (data.error) return;

      const list = document.getElementById('comment-list');
      const noComments = list.querySelector('.no-comments');
      if (noComments) noComments.remove();

      const div = document.createElement('div');
      div.className = 'comment';
      div.dataset.commentId = data.id;
      div.innerHTML = `
        <div class="comment-header">
          <strong><a href="/profile/${escapeHtml(data.author)}">${escapeHtml(data.author)}</a></strong>
          <span class="comment-date">${data.created_at.slice(0, 10)}</span>
        </div>
        <p>${escapeHtml(data.text)}</p>
      `;
      list.appendChild(div);
      textarea.value = '';
    } catch (e) {
      console.error('Comment failed', e);
    }
  });
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}
