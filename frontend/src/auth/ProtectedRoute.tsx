import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import type { Role } from "./AuthProvider";
import { useAuth } from "./AuthProvider";

/**
 * Client-side gate for navigation only. The API enforces every permission;
 * this just avoids showing screens the user cannot use.
 */
export function ProtectedRoute({ children, role }: { children: ReactNode; role?: Role | Role[] }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <p className="muted" aria-busy="true">Carregando…</p>;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (role && ![role].flat().includes(user.role)) {
    return (
      <section className="card">
        <h2>Acesso restrito</h2>
        <p>Seu perfil não tem permissão para acessar esta área.</p>
      </section>
    );
  }
  return <>{children}</>;
}
