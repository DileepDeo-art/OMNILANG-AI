const TOKEN_KEY = "omnilang_access_token";
const USER_KEY = "omnilang_user";

function getStorage(remember) {
  return remember ? localStorage : sessionStorage;
}

export function saveAuthSession({ accessToken, user, remember = false }) {
  clearAuthSession();
  const storage = getStorage(remember);
  storage.setItem(TOKEN_KEY, accessToken);
  storage.setItem(USER_KEY, JSON.stringify(user));
}

export function getAuthToken() {
  return (
    sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || null
  );
}

export function getStoredUser() {
  try {
    const raw =
      sessionStorage.getItem(USER_KEY) || localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function updateStoredUser(user) {
  const inSession = Boolean(sessionStorage.getItem(TOKEN_KEY));
  const storage = inSession ? sessionStorage : localStorage;
  if (storage.getItem(TOKEN_KEY)) {
    storage.setItem(USER_KEY, JSON.stringify(user));
  }
}

export function isAuthenticated() {
  return Boolean(getAuthToken());
}

export function clearAuthSession() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}
