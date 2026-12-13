import { createRoot } from "react-dom/client";
import "@fontsource-variable/commissioner/wght.css";
import "@fontsource/barlow-condensed/latin-600.css";
import "@fontsource-variable/newsreader";
import { App } from "./App";
import "./theme.css";

createRoot(document.getElementById("root")!).render(<App />);
