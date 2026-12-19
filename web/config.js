// Deployment settings for the web pages. Leave apiBase empty to use the same origin (local `redflagged serve`).
window.REDFLAGGED = {
  apiBase: "",   // e.g. "https://abc123.execute-api.ap-south-1.amazonaws.com"
  callsUrl: "",  // e.g. "wss://def456.execute-api.ap-south-1.amazonaws.com/calls"
  // Where people get each app. Change these when you publish (store links, your own download page).
  downloads: {
    android: "https://github.com/charanjot27/RedFlagged/blob/main/mobile/android/README.md",
    iphone: "https://github.com/charanjot27/RedFlagged/blob/main/mobile/ios/README.md",
    browser: "https://github.com/charanjot27/RedFlagged/blob/main/extension/README.md",
    desktop: "https://github.com/charanjot27/RedFlagged/blob/main/desktop/README.md",
    telegram: "", // e.g. "https://t.me/your_bot"
  },
};
