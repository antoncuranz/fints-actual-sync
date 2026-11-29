import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { App } from "./Dashboard"
import { ThemeProvider } from "./components/provider/ThemeProvider"
import "./styles.css"

const client = new QueryClient()

createRoot(document.getElementById("app")!).render(
  <StrictMode>
    <ThemeProvider storageKey="theme">
      <QueryClientProvider client={client}>
        <App />
      </QueryClientProvider>
    </ThemeProvider>
  </StrictMode>,
)
