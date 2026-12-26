import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App.jsx";
import { AuthProvider } from "./auth/AuthContext.jsx";
import { TenantProvider } from "./auth/TenantContext.jsx";
import "./styles.css";

const savedTheme = window.localStorage.getItem("eventflow-theme");
document.documentElement.classList.toggle("light", savedTheme === "light");
document.documentElement.classList.toggle("dark", savedTheme !== "light");

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <TenantProvider>
          <App />
        </TenantProvider>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
