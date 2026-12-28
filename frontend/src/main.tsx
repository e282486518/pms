import { createRoot } from "react-dom/client";
import "@fontsource-variable/manrope";
import "@openuidev/react-ui/styles/index.css";
import "./styles/index.css";
import App from "./App";

createRoot(document.getElementById("root")!).render(<App />);
