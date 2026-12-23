/**
 * Opens the side panel, and handles GitHub sign-in.
 *
 * Sign-in runs here because this code keeps going even if the panel is closed
 * while GitHub's window is open. The panel (see lib/auth.ts) sends a message and
 * waits, and chrome.storage tells it when the sign-in has been saved.
 */
import { BACKEND_URL, GITHUB_CLIENT_ID } from "./lib/config";

// Clicking the toolbar icon opens and closes the panel.
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "SIGN_IN_WITH_GITHUB") {
    signInWithGithub()
      .then(sendResponse)
      .catch((err: unknown) =>
        sendResponse({ error: err instanceof Error ? err.message : "Sign-in failed." })
      );
    return true; // keep the message channel open for the async response above
  }
});

async function signInWithGithub(): Promise<{ username: string }> {
  const redirectUri = chrome.identity.getRedirectURL();
  // GitHub sends this back unchanged. If it doesn't match, the reply isn't for
  // the sign-in we started.
  const state = crypto.randomUUID();
  const authUrl =
    `https://github.com/login/oauth/authorize` +
    `?client_id=${GITHUB_CLIENT_ID}` +
    `&scope=read:user` +
    `&redirect_uri=${encodeURIComponent(redirectUri)}` +
    `&state=${state}`;

  const redirectUrl = await chrome.identity.launchWebAuthFlow({
    url: authUrl,
    interactive: true,
  });
  if (!redirectUrl) throw new Error("GitHub sign-in was cancelled.");

  const reply = new URL(redirectUrl).searchParams;
  if (reply.get("state") !== state) throw new Error("GitHub sign-in didn't match. Try again.");
  const code = reply.get("code");
  if (!code) throw new Error("GitHub did not return an authorization code.");

  const res = await fetch(`${BACKEND_URL}/auth/github/callback/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  if (!res.ok) throw new Error(`GitHub sign-in failed (${res.status}).`);

  const data = await res.json();
  await chrome.storage.local.set({
    access_token: data.access,
    refresh_token: data.refresh,
    github_username: data.username,
  });

  return { username: data.username };
}
