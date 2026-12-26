import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import Icon from "../components/Icon.jsx";
import { Alert, Button, Field, PasswordField } from "../components/UI.jsx";

export default function LoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await signIn({ username, password });
      navigate("/", { replace: true });
    } catch (requestError) {
      setError(requestError.message || "Could not sign in. Check your credentials and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="w-full max-w-[420px] rounded-xl border border-line bg-panel p-6 sm:p-8">
      <div className="mb-5">
        <h1 className="font-display text-2xl font-semibold tracking-tight text-ink">Sign in to EventFlow</h1>
        <p className="mt-1 text-sm text-muted">Access your tenant notifications and API keys.</p>
      </div>
      {error && <Alert className="mb-4">{error}</Alert>}
      <form className="space-y-4" onSubmit={handleSubmit}>
        <Field autoComplete="username" label="Username" name="username" onChange={(event) => setUsername(event.target.value)} required value={username} />
        <PasswordField autoComplete="current-password" label="Password" name="password" onChange={(event) => setPassword(event.target.value)} required value={password} />
        <Button className="w-full" loading={busy} type="submit">
          Sign in <Icon name="arrow" size={16} />
        </Button>
      </form>
      <div className="mt-6 border-t border-line pt-5 text-center text-sm text-muted">
        New to EventFlow? <Link className="focus-ring rounded text-ink hover:text-brand" to="/register">Create an account</Link>
      </div>
    </section>
  );
}
