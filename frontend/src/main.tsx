import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/newsreader";
import { App } from "./App";
import "./theme.css";

createRoot(document.getElementById("root")!).render(<App />);
