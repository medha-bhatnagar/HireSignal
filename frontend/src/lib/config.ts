// Filled in when the extension is built (see vite.config.ts): your own computer
// for "npm run build", or the address in live-server.json for "npm run build:live".
declare const __BACKEND_URL__: string;
export const BACKEND_URL = __BACKEND_URL__;
export const API_URL = `${BACKEND_URL}/api`;

// The GitHub OAuth App's client id -- public, safe to ship inside the
// extension bundle (unlike the client secret, which lives only in the
// Django backend's environment variables and is never sent to, or stored
// in, the extension). Get this from your OAuth App's settings page after
// registering it at github.com/settings/developers.
export const GITHUB_CLIENT_ID = "Ov23liHUrQwXOYZJoZ6r";
