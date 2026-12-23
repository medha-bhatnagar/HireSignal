import { useEffect, useState } from "react";
import { getAuthState, signInWithGithub, signOut, type AuthState } from "../lib/auth";
import { BACKEND_URL } from "../lib/config";

/** Sign-in is optional. It raises the hourly limit and saves a search history. */
export function Account() {
  const [auth, setAuth] = useState<AuthState>({ signedIn: false });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const update = () => void getAuthState().then(setAuth);
    update();
    // Covers a sign-in that finishes, or runs out, while the panel is open.
    chrome.storage.onChanged.addListener(update);
    return () => chrome.storage.onChanged.removeListener(update);
  }, []);

  async function signIn() {
    setError(null);
    try {
      await signInWithGithub();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    }
  }

  return (
    <footer>
      <p>AI estimates from public GitHub activity. Not a hiring decision.</p>
      <p>
        {auth.signedIn ? (
          <>
            Signed in as {auth.username}. <button onClick={() => void signOut()}>Sign out</button>
          </>
        ) : (
          <button onClick={() => void signIn()}>Sign in with GitHub</button>
        )}
        <a href={`${BACKEND_URL}/privacy/`} target="_blank" rel="noreferrer">
          Privacy
        </a>
      </p>
      {error && <p role="alert">{error}</p>}
    </footer>
  );
}
