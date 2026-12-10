import { BrowserRouter, Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { useConversationCounts } from "./conversations/api";
import { useReservationCounts } from "./reservations/api";
import { AuthProvider, ROLE_LABELS, useAuth } from "./auth/AuthProvider";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { AcceptInvitePage } from "./pages/AcceptInvitePage";
import { EmployeesPage } from "./pages/EmployeesPage";
import { HoursPage } from "./pages/HoursPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { ConversationPage } from "./pages/ConversationPage";
import { ConversationsPage } from "./pages/ConversationsPage";
import { LoginPage } from "./pages/LoginPage";
import { MenuPage } from "./pages/MenuPage";
import { ReservationForm } from "./pages/ReservationForm";
import { ReservationPage } from "./pages/ReservationPage";
import { ReservationsPage } from "./pages/ReservationsPage";
import { ReservationRulesPage } from "./pages/ReservationRulesPage";
import { RestaurantProfilePage } from "./pages/RestaurantProfilePage";
import { SetupChecklist } from "./pages/SetupChecklist";
import { WhatsAppPage } from "./pages/WhatsAppPage";
import { PasswordResetConfirmPage, PasswordResetPage } from "./pages/PasswordResetPage";

function Header() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const counts = useConversationCounts(Boolean(user));
  const reservationCounts = useReservationCounts(Boolean(user) && user?.role !== "attendant");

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
          <Link to="/conversas">
            Conversas{counts ? ` (${counts.waiting_human})` : ""}
            {counts && (counts.mine_alerts > 0 || counts.all_alerts > 0) && (
              <> <span className="badge" aria-label="Alerta de inatividade">!</span></>
            )}
          </Link>
          <Link to="/reservas">
            Reservas{reservationCounts ? ` (${reservationCounts.pending + reservationCounts.large_group_unseen})` : ""}
          </Link>
          {user.role !== "attendant" && (
            <>
              <Link to="/restaurante">Restaurante</Link>
              <Link to="/horarios">Horários</Link>
              <Link to="/regras-de-reserva">Regras de reserva</Link>
              <Link to="/cardapio">Cardápio</Link>
              <Link to="/base-de-conhecimento">Base de conhecimento</Link>
              <Link to="/whatsapp">WhatsApp</Link>
            </>
          )}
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
      {user.role === "admin" && <SetupChecklist />}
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
          <Route path="/restaurante"
            element={<ProtectedRoute role={["admin", "manager"]}><RestaurantProfilePage /></ProtectedRoute>} />
          <Route path="/regras-de-reserva"
            element={<ProtectedRoute role={["admin", "manager"]}><ReservationRulesPage /></ProtectedRoute>} />
          <Route path="/horarios"
            element={<ProtectedRoute role={["admin", "manager"]}><HoursPage /></ProtectedRoute>} />
          <Route path="/cardapio"
            element={<ProtectedRoute role={["admin", "manager"]}><MenuPage /></ProtectedRoute>} />
          <Route path="/base-de-conhecimento"
            element={<ProtectedRoute role={["admin", "manager"]}><KnowledgePage /></ProtectedRoute>} />
          <Route path="/whatsapp"
            element={<ProtectedRoute role={["admin", "manager"]}><WhatsAppPage /></ProtectedRoute>} />
          <Route path="/conversas"
            element={<ProtectedRoute role={["admin", "manager", "attendant"]}><ConversationsPage /></ProtectedRoute>} />
          <Route path="/conversas/:id"
            element={<ProtectedRoute role={["admin", "manager", "attendant"]}><ConversationPage /></ProtectedRoute>} />
          <Route path="/reservas"
            element={<ProtectedRoute role={["admin", "manager", "attendant"]}><ReservationsPage /></ProtectedRoute>} />
          <Route path="/reservas/nova"
            element={<ProtectedRoute role={["admin", "manager", "attendant"]}><ReservationForm /></ProtectedRoute>} />
          <Route path="/reservas/:id/alterar"
            element={<ProtectedRoute role={["admin", "manager", "attendant"]}><ReservationForm /></ProtectedRoute>} />
          <Route path="/reservas/:id"
            element={<ProtectedRoute role={["admin", "manager", "attendant"]}><ReservationPage /></ProtectedRoute>} />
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
