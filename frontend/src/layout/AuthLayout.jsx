import Icon from "../components/Icon.jsx";
import { ThemeToggle } from "../components/UI.jsx";

export default function AuthLayout({ children }) {
  return (
    <div className="flex min-h-screen flex-col bg-canvas px-4 text-ink">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between py-5">
        <a className="focus-ring inline-flex items-center gap-2.5 rounded-md" href="/login">
          <span className="grid h-8 w-8 place-items-center rounded-md bg-brand text-brand-ink"><Icon name="logo" size={19} /></span>
          <span className="font-display text-xl font-semibold">EventFlow</span>
        </a>
        <ThemeToggle />
      </header>
      <main className="flex flex-1 items-center justify-center py-10">{children}</main>
      <footer className="pb-5 text-center text-xs text-subtle">EventFlow notification platform</footer>
    </div>
  );
}
