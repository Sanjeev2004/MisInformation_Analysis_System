document.addEventListener("DOMContentLoaded", () => {
  let voterToken = localStorage.getItem("signalwatch-voter");
  if (!voterToken) {
    voterToken = 'voter_' + Math.random().toString(36).substring(2, 15) + Math.random().toString(36).substring(2, 15);
    localStorage.setItem("signalwatch-voter", voterToken);
  }

  function toast(message) {
    const element = document.getElementById("toast");
    if (element) {
      element.textContent = message;
      element.classList.add("show");
      clearTimeout(toast.timer);
      toast.timer = setTimeout(() => element.classList.remove("show"), 2600);
    }
  }

  async function submitFeedback(button) {
    try {
      const postId = button.dataset.post;
      const voteVal = parseInt(button.dataset.vote, 10);
      
      const response = await fetch(`/feedback/${postId}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          vote: voteVal,
          voter_token: voterToken
        })
      });
      
      if (response.ok) {
        const result = await response.json();
        // Update both upvote and downvote counters
        document.querySelectorAll(`.vote[data-post="${postId}"]`).forEach(item => {
          const bold = item.querySelector("b");
          if (bold) {
            bold.textContent = parseInt(item.dataset.vote, 10) === 1 ? result.thumbs_up : result.thumbs_down;
          }
        });
        toast("Feedback recorded — thank you.");
      } else {
        const errText = await response.text();
        toast("Error: " + errText);
      }
    } catch (error) {
      toast("Error: " + error.message);
    }
  }

  document.addEventListener("click", event => {
    const voteBtn = event.target.closest(".vote");
    if (voteBtn) {
      event.preventDefault();
      submitFeedback(voteBtn);
    }
  });
});
