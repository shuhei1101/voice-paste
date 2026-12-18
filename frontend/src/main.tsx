import "@mantine/core/styles.layer.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./app/app";

const root = document.getElementById("root");
if (root === null) throw new Error("描画先の #root がありません");

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
