"use strict";

// ================= Configuration (these values are public, not secrets) =================
const CONFIG = {
  apiBase: "https://YOUR_API_ID.execute-api.us-east-1.amazonaws.com/prod",
  cognitoDomain: "https://YOUR_COGNITO_DOMAIN.auth.us-east-1.amazoncognito.com",
  clientId: "YOUR_APP_CLIENT_ID",
  redirectUri: window.location.origin + "/",
  scopes: "openid email profile"
};

const TOKEN_KEY = "academic_chat_tokens";

// ================= Elements =================
const loginView = document.getElementById("loginView");
const chatView = document.getElementById("chatView");
const loginStatus = document.getElementById("loginStatus");
const userNameEl = document.getElementById("userName");
const messagesEl = document.getElementById("messages");
const formEl = document.getElementById("chatForm");
const promptEl = document.getElementById("prompt");
const sendBtn = document.getElementById("sendBtn");

// ================= Small helpers =================
function base64Url(bytes) {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomValue() {
  return base64Url(crypto.getRandomValues(new Uint8Array(32)));
}

// Decode JWT claims for DISPLAY only. The API Gateway authorizer verifies the token.
function decodeJwtClaims(token) {
  const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  const padded = part.padEnd(Math.ceil(part.length / 4) * 4, "=");
  const bytes = Uint8Array.from(atob(padded), c => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

function storage(action, value) {
  try {
    if (action === "get") return JSON.parse(sessionStorage.getItem(TOKEN_KEY));
    if (action === "set") sessionStorage.setItem(TOKEN_KEY, JSON.stringify(value));
    if (action === "clear") sessionStorage.removeItem(TOKEN_KEY);
  } catch (e) {
    return null;
  }
  return null;
}

// ================= Authentication (Cognito Hosted UI + PKCE) =================
async function startSignIn() {
  const verifier = randomValue();
  const state = randomValue();
  sessionStorage.setItem("pkce_verifier", verifier);
  sessionStorage.setItem("oauth_state", state);

  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  const challenge = base64Url(new Uint8Array(digest));

  const params = new URLSearchParams({
    client_id: CONFIG.clientId,
    response_type: "code",
    redirect_uri: CONFIG.redirectUri,
    scope: CONFIG.scopes,
    state: state,
    code_challenge: challenge,
    code_challenge_method: "S256"
  });
  window.location.assign(`${CONFIG.cognitoDomain}/oauth2/authorize?${params}`);
}

async function handleCallback() {
  const params = new URLSearchParams(window.location.search);
  if (!params.has("code") && !params.has("error")) return;

  const expectedState = sessionStorage.getItem("oauth_state");
  const verifier = sessionStorage.getItem("pkce_verifier");
  sessionStorage.removeItem("oauth_state");
  sessionStorage.removeItem("pkce_verifier");
  history.replaceState({}, document.title, CONFIG.redirectUri);   // remove ?code= from the URL

  if (!expectedState || params.get("state") !== expectedState) {
    throw new Error("Login state did not match. Please sign in again.");
  }
  if (params.get("error")) throw new Error("Sign-in was cancelled or failed.");
  if (!verifier) throw new Error("Missing PKCE verifier. Please sign in again.");

  const response = await fetch(`${CONFIG.cognitoDomain}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: CONFIG.clientId,
      redirect_uri: CONFIG.redirectUri,
      code: params.get("code"),
      code_verifier: verifier
    })
  });
  const result = await response.json();
  if (!response.ok || !result.id_token) throw new Error("Sign-in failed. Please try again.");

  const claims = decodeJwtClaims(result.id_token);
  storage("set", { idToken: result.id_token, expiresAt: claims.exp * 1000 });
}

function getValidToken() {
  const tokens = storage("get");
  if (!tokens || !tokens.idToken || Date.now() > tokens.expiresAt - 60000) {
    storage("clear");
    return null;
  }
  return tokens.idToken;
}

function signOut() {
  storage("clear");
  const params = new URLSearchParams({ client_id: CONFIG.clientId, logout_uri: CONFIG.redirectUri });
  window.location.assign(`${CONFIG.cognitoDomain}/logout?${params}`);
}

// ================= API calls (every call sends the Cognito token) =================
async function apiRequest(path, method, body) {
  const token = getValidToken();
  if (!token) {
    showLogin("Your session has expired. Please sign in again.");
    throw new Error("Not signed in");
  }
  const response = await fetch(CONFIG.apiBase + path, {
    method: method,
    headers: { "Content-Type": "application/json", "Authorization": token },
    body: body ? JSON.stringify(body) : undefined
  });
  if (response.status === 401) {
    storage("clear");
    showLogin("Your session has expired. Please sign in again.");
    throw new Error("Unauthorized");
  }
  let data = {};
  try { data = await response.json(); } catch (e) { /* empty body */ }
  if (!response.ok) throw new Error(data.error || data.message || ("Error " + response.status));
  return data;
}

// ================= UI =================
function addMessage(text, type) {
  const div = document.createElement("div");
  div.className = "msg " + type;
  div.textContent = text;            // textContent = safe, never interpreted as HTML
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return div;
}

function addDownloadLink(url, label) {
  const div = document.createElement("div");
  div.className = "msg info";
  const link = document.createElement("a");
  link.href = url;
  link.textContent = label;
  div.append("Your file is ready: ", link, " (link valid for 5 minutes)");
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function showLogin(message) {
  chatView.hidden = true;
  loginView.hidden = false;
  loginStatus.textContent = message || "";
}

async function showChat(token) {
  loginView.hidden = true;
  chatView.hidden = false;
  messagesEl.innerHTML = "";

  const claims = decodeJwtClaims(token);
  userNameEl.textContent = claims.name || claims.email || "User";   // Task 15

  // Task 14: load this user's history automatically
  const loading = addMessage("Loading your conversation...", "info");
  try {
    const data = await apiRequest("/history", "GET");
    loading.remove();
    if (data.user_name) userNameEl.textContent = data.user_name;
    if (!data.messages || data.messages.length === 0) {
      addMessage("Welcome! Start a new conversation.", "info").id = "welcomeMsg";
    }
    for (const m of data.messages || []) {
      addMessage(m.content, m.role === "user" ? "user" : "ai");
    }
  } catch (error) {
    loading.remove();
    if (!loginView.hidden) return;
    addMessage("Could not load your history: " + error.message, "error");
  }
  promptEl.focus();
}

async function sendMessage(event) {
  event.preventDefault();
  const userPrompt = promptEl.value.trim();
  if (!userPrompt) return;

  const welcome = document.getElementById("welcomeMsg");
  if (welcome) welcome.remove();
  addMessage(userPrompt, "user");
  promptEl.value = "";
  sendBtn.disabled = true;
  const typingEl = addMessage("AI is typing...", "ai typing");

  try {
    const data = await apiRequest("/chat", "POST", { user_prompt: userPrompt });
    typingEl.remove();
    addMessage(data.response, "ai");
  } catch (error) {
    typingEl.remove();
    if (loginView.hidden) addMessage("Error: " + error.message, "error");
  } finally {
    sendBtn.disabled = false;
    promptEl.focus();
  }
}

async function downloadHistory(format, button) {
  button.disabled = true;
  const statusEl = addMessage("Preparing your " + format.toUpperCase() + " file...", "info");
  try {
    const data = await apiRequest("/export", "POST", { format: format });
    statusEl.remove();
    addDownloadLink(data.download_url, "Download chat history (" + format.toUpperCase() + ")");
    window.location.href = data.download_url;
  } catch (error) {
    statusEl.remove();
    if (loginView.hidden) addMessage("Error: " + error.message, "error");
  } finally {
    button.disabled = false;
  }
}

// ================= Start =================
document.getElementById("signInBtn").addEventListener("click", () => {
  startSignIn().catch(e => { loginStatus.textContent = e.message; });
});
document.getElementById("signOutBtn").addEventListener("click", signOut);
formEl.addEventListener("submit", sendMessage);
document.getElementById("downloadTxtBtn").addEventListener("click", e => downloadHistory("txt", e.target));
document.getElementById("downloadPdfBtn").addEventListener("click", e => downloadHistory("pdf", e.target));

(async function init() {
  try {
    await handleCallback();
  } catch (error) {
    showLogin(error.message);
    return;
  }
  const token = getValidToken();
  if (token) {
    showChat(token);
  } else {
    showLogin();
  }
})();
