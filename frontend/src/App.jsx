import { Navigate, Outlet, Route, Routes, useLocation } from "react-router";
import { useAuth } from "./auth/AuthContext.jsx";
import { useTenants } from "./auth/TenantContext.jsx";
import AppLayout from "./layout/AppLayout.jsx";
import AuthLayout from "./layout/AuthLayout.jsx";
import { Spinner } from "./components/UI.jsx";
import ApiKeysPage from "./pages/ApiKeysPage.jsx";
import CreateNotificationPage from "./pages/CreateNotificationPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import NotificationsPage from "./pages/NotificationsPage.jsx";
import OverviewPage from "./pages/OverviewPage.jsx";
import RegisterPage from "./pages/RegisterPage.jsx";
import TenantsPage from "./pages/TenantsPage.jsx";

function CenteredLoading() {
  return <div className="grid min-h-64 place-items-center"><Spinner label="Loading workspace" /></div>;
}

function RequireAuth() {
  const { isAuthenticated } = useAuth();
  const location = useLocation();
  return isAuthenticated ? <Outlet /> : <Navigate to="/login" replace state={{ from: location }} />;
}

function RequireTenant() {
  const { activeTenant, loading } = useTenants();
  if (loading) return <CenteredLoading />;
  return activeTenant ? <Outlet /> : <Navigate to="/tenants" replace />;
}

function GuestOnly() {
  const { isAuthenticated } = useAuth();
  const { activeTenant, loading } = useTenants();
  if (!isAuthenticated) return <Outlet />;
  if (loading) return <CenteredLoading />;
  return <Navigate to={activeTenant ? "/" : "/tenants"} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route element={<GuestOnly />}>
        <Route path="/login" element={<AuthLayout><LoginPage /></AuthLayout>} />
        <Route path="/register" element={<AuthLayout><RegisterPage /></AuthLayout>} />
      </Route>
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route path="tenants" element={<TenantsPage />} />
          <Route element={<RequireTenant />}>
            <Route index element={<OverviewPage />} />
            <Route path="notifications" element={<NotificationsPage />} />
            <Route path="notifications/new" element={<CreateNotificationPage />} />
            <Route path="api-keys" element={<ApiKeysPage />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
