// The Vista POC UI, mounted at /app.  Its styles are imported here, not in main.tsx, so they load only on this route.
import "@fontsource/poppins/600.css"; // the Vista wordmark only
import "@fontsource/geist-sans/400.css";
import "@fontsource/geist-sans/500.css";
import "@fontsource/geist-sans/600.css";
import "@fontsource/geist-mono/400.css";
import "@fontsource/geist-mono/500.css";
import "./tokens.css";
import "./app.css";
import "./screens.css";
import App from "./App";

export default function VistaApp() {
  return <App />;
}
