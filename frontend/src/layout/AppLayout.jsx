import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import { useTenants } from "../auth/TenantContext.jsx";
import Icon from "../components/Icon.jsx";
import { IconButton, ThemeToggle } from "../components/UI.jsx";

const navigation = [
  { to: "/", label: "Overview", icon: "overview", end: true },
  { to: "/notifications", label: "Notifications", icon: "bell", end: true },
  { to: "/notifications/new", label: "Create notification", icon: "send" },
  { to: "/api-keys", label: "API keys", icon: "key" },
  { to: "/tenants", label: "Tenants", icon: "buildings" },
];

function Sidebar({ open, onClose }) {
  const { session, signOut } = useAuth();
  const navigate = useNavigate();

  async function handleSignOut() {
    try {
      await signOut();
    } catch {
      // The local session is cleared by AuthContext even if the API is unavailable.
    }
    onClose();
    navigate("/login", { replace: true });
  }

  return (
    <>
      {open && <button aria-label="Close navigation" className="fixed inset-0 z-30 bg-black/60 lg:hidden" onClick={onClose} type="button" />}
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-line bg-sidebar transition-transform duration-150 lg:static lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex h-14 items-center justify-between border-b border-line px-4">
          <a className="focus-ring inline-flex items-center gap-2.5 rounded-md" href="/">
            <span className="grid h-8 w-8 place-items-center rounded-md bg-brand text-brand-ink"><Icon name="logo" size={19} /></span>
            <span className="font-display text-xl font-semibold">EventFlow</span>
          </a>
          <IconButton className="h-8 w-8 lg:hidden" label="Close navigation" onClick={onClose}><Icon name="close" size={16} /></IconButton>
        </div>

        <nav aria-label="Primary" className="flex flex-1 flex-col gap-1 px-3 py-4">
          {navigation.map((item) => (
            <NavLink
              end={item.end}
              key={item.to}
              onClick={onClose}
              to={item.to}
              className={({ isActive }) => `focus-ring flex min-h-10 items-center gap-3 rounded-md px-3 text-sm transition-colors ${isActive ? "bg-brand/25 text-ink" : "text-muted hover:bg-panel-high hover:text-ink"}`}
            >
              <Icon name={item.icon} size={17} />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-line p-3">
          <div className="mb-2 truncate px-3 text-xs text-subtle">Signed in as {session?.username || "user"}</div>
          <button className="focus-ring flex min-h-10 w-full items-center gap-3 rounded-md px-3 text-sm text-muted transition-colors hover:bg-panel-high hover:text-ink" onClick={handleSignOut} type="button">
            <Icon name="logout" size={17} /> Sign out
          </button>
        </div>
      </aside>
    </>
  );
}

function Topbar({ onMenu }) {
  const { tenants, activeTenant, selectTenant, loading } = useTenants();
  const { session } = useAuth();

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-line bg-canvas/95 px-4 backdrop-blur-sm sm:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <IconButton className="h-9 w-9 lg:hidden" label="Open navigation" onClick={onMenu}><Icon name="menu" size={18} /></IconButton>
        <span className="hidden truncate text-sm font-semibold text-ink sm:block">{activeTenant?.name || "Workspace"}</span>
      </div>
      <div className="flex items-center gap-2">
        <label className="sr-only" htmlFor="active-tenant">Active tenant</label>
        <select
          className="focus-ring max-w-[46vw] rounded-md border border-line bg-panel px-2.5 py-2 text-xs text-ink sm:max-w-64 sm:text-sm"
          disabled={loading || tenants.length === 0}
          id="active-tenant"
          onChange={(event) => selectTenant(event.target.value)}
          value={activeTenant?.id || ""}
        >
          {tenants.length === 0 ? <option value="">{loading ? "Loading tenants…" : "Create a tenant"}</option> : tenants.map((tenant) => <option key={tenant.id} value={tenant.id}>{tenant.name}</option>)}
        </select>
        <ThemeToggle />
        <span className="hidden max-w-36 items-center gap-2 truncate rounded-md border border-line bg-panel px-2 py-2 text-xs text-muted md:flex">
          <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand text-[10px] font-semibold text-brand-ink">{session?.username?.slice(0, 2).toUpperCase() || "EF"}</span>
          <span className="truncate">{session?.username || "Account"}</span>
        </span>
      </div>
    </header>
  );
}

export default function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="min-h-screen bg-canvas text-ink lg:flex">
      <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
      <div className="min-w-0 flex-1">
        <Topbar onMenu={() => setMenuOpen(true)} />
        <main className="mx-auto w-full max-w-[1440px] p-4 sm:p-6 lg:p-8"><Outlet /></main>
      </div>
    </div>
  );
}
