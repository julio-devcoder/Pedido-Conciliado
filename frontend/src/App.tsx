import { AdminApp } from "./pages/AdminApp";
import { PublicPayPage } from "./pages/PublicPayPage";

export function App() {
  const path = window.location.pathname;
  if (path.startsWith("/pay/")) {
    const token = decodeURIComponent(path.slice("/pay/".length).split("/")[0] || "");
    return <PublicPayPage token={token} />;
  }
  return <AdminApp />;
}
