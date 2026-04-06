function startCountdown(spotId) {
    const td = document.querySelector(`#countdown-${spotId}`);
    if (td) return; // Prevent starting countdown again if already running

    const button = event.target;
    const newSpan = document.createElement("span");
    newSpan.classList.add("countdown", "green");
    newSpan.id = `countdown-${spotId}`;
    let seconds = 2700; // 45 minutes

    function formatTime(secs) {
        const m = Math.floor(secs / 60);
        const s = secs % 60;
        return `${m}m ${s < 10 ? '0' : ''}${s}s`;
    }

    const interval = setInterval(() => {
        if (seconds <= 0) {
            clearInterval(interval);
            newSpan.textContent = "Time's up!";
            newSpan.classList.remove("green");
            newSpan.classList.add("red");
        } else {
            newSpan.textContent = formatTime(seconds--);
        }
    }, 1000);

    button.parentNode.replaceChild(newSpan, button);
}

function updateDateTime() {
    const now = new Date();
    const day = String(now.getDate()).padStart(2, '0');
    const month = String(now.getMonth() + 1).padStart(2, '0'); // Month is 0-indexed
    const year = now.getFullYear();
    const hours = String(now.getHours()).padStart(2, '0');
    const minutes = String(now.getMinutes()).padStart(2, '0');
    const seconds = String(now.getSeconds()).padStart(2, '0');

    const formatted = `${day}/${month}/${year}, ${hours}:${minutes}:${seconds}`;
    document.getElementById('datetime').textContent = formatted;
}

setInterval(updateDateTime, 1000);
updateDateTime();

