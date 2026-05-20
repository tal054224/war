document.addEventListener("DOMContentLoaded", () => {
    console.log("Command Center initialized.");

    // This will later fetch from our FastAPI backend:
    // fetch('/api/state').then(...)

    // Dummy data for testing the UI animations
    const intelFeed = document.getElementById("intel-feed");
    
    setTimeout(() => {
        intelFeed.innerHTML = ''; // Clear placeholder
        addIntelEntry("System Online. Synchronizing with World Engine...");
    }, 1000);

    setTimeout(() => {
        addIntelEntry("Agent 'General Smith' reflection completed.");
    }, 3000);
});

function addIntelEntry(text) {
    const feed = document.getElementById("intel-feed");
    const div = document.createElement("div");
    div.className = "feed-item";
    
    const time = new Date().toLocaleTimeString([], {hour12: false});
    div.innerHTML = `<span style="color: var(--text-muted)">[${time}]</span> ${text}`;
    
    feed.prepend(div);
}
