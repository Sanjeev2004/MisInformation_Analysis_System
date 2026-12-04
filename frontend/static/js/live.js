document.addEventListener("DOMContentLoaded", () => {
  if (!window.EventSource) return;
  const source = new EventSource("/events");
  let primed = false;
  source.addEventListener("update", () => {
    // The stream emits the current state immediately. Ignore that first event
    // so the page does not reload itself in a loop.
    if (!primed) {
      primed = true;
      return;
    }
    window.location.reload();
  });
});
