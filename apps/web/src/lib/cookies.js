export function getCookie(name) {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) return parts.pop().split(';').shift();
  return null;
}

const WEEK_IN_SECONDS = 7 * 24 * 60 * 60;

export function setCookie(name, value, maxAgeSeconds = WEEK_IN_SECONDS) {
  document.cookie = `${name}=${value};max-age=${maxAgeSeconds};path=/;SameSite=Lax`;
}

export function deleteCookie(name) {
  setCookie(name, '', 0);
}
