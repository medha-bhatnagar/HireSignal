import { useEffect, useState } from "react";

// GitHub pages that look like github.com/<username> but aren't people.
const NOT_PEOPLE = new Set(
  ("about account apps codespaces collections contact copilot customer-stories dashboard enterprise events " +
    "explore features issues join login logout marketplace models new notifications orgs organizations pricing " +
    "projects pulls readme search security sessions settings signup site sponsors stars team topics trending " +
    "watching").split(" ")
);

/** The username in a GitHub profile address, or null for any other page. */
export function usernameFrom(address: string | undefined): string | null {
  if (!address) return null;
  const { origin, pathname } = new URL(address);
  if (origin !== "https://github.com") return null;
  const name = pathname.match(/^\/([a-z\d](?:-?[a-z\d]){0,38})\/?$/i)?.[1];
  return name && !NOT_PEOPLE.has(name.toLowerCase()) ? name : null;
}

/** The profile open in this window. It changes as the person browses. */
export function useCurrentProfile(): string | null {
  const [username, setUsername] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    async function check() {
      // Chrome only shares the address of GitHub tabs, because GitHub is the only
      // site in host_permissions.
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (current) setUsername(usernameFrom(tab?.url));
    }
    void check();
    chrome.tabs.onActivated.addListener(check);
    chrome.tabs.onUpdated.addListener(check);
    return () => {
      current = false;
      chrome.tabs.onActivated.removeListener(check);
      chrome.tabs.onUpdated.removeListener(check);
    };
  }, []);

  return username;
}
