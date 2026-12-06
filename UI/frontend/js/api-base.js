// Same origin as the page, under the page's own base path: "" when the app is
// served at "/" (local development), "/machinex" when a reverse proxy serves
// it at "/machinex/" (Azure deployment).
export const API = new URL(".", document.baseURI).pathname.replace(/\/$/, "");
