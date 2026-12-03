import { BrowserRouter, Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { AuthProvider, ROLE_LABELS, useAuth } from "./auth/AuthProvider";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { AcceptInvitePage } from "./pages/AcceptInvitePage";
import { EmployeesPage } from "./pages/EmployeesPage";
import { LoginPage } from "./pages/LoginPage";
import { PasswordResetConfirmPage, PasswordResetPage } from "./pages/PasswordResetPage";

function Header() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  async function handleLogout() {
    await logout().catch(() => undefined);
    navigate("/login", { replace: true });
  }

  return (
    <header className="topbar">
      <h1><Link to="/">Secretária Web</Link></h1>
      {user && (
        <nav aria-label="Principal">
          <Link to="/">Início</Link>
          {user.role === "admin" && <Link to="/funcionarios">Funcionários</Link>}
          <span className="muted user-email">{user.email}</span>
          <button type="button" className="secondary" onClick={() => void handleLogout()}>Sair</button>
        </nav>
      )}
    </header>
  );
}

function HomePage() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <section className="card">
      <h2>Início</h2>
      <p>Olá, {user.name || user.email}.</p>
      <p className="muted">Perfil: {ROLE_LABELS[user.role]}</p>
    </section>
  );
}

export function AppRoutes() {
  return (
    <>
      <Header />
      <main className="content">
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/aceitar-convite" element={<AcceptInvitePage />} />
          <Route path="/redefinir-senha" element={<PasswordResetPage />} />
          <Route path="/redefinir-senha/confirmar/:uid/:token" element={<PasswordResetConfirmPage />} />
          <Route path="/" element={<ProtectedRoute><HomePage /></ProtectedRoute>} />
          <Route path="/funcionarios"
            element={<ProtectedRoute role="admin"><EmployeesPage /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
