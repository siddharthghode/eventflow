import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import Icon from "../components/Icon.jsx";
import { Alert, Button, Field, PasswordField } from "../components/UI.jsx";

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [values, setValues] = useState({ username: "", email: "", password: "", confirmPassword: "" });
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [busy, setBusy] = useState(false);

  function update(field) {
    return (event) => setValues((current) => ({ ...current, [field]: event.target.value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setFieldErrors({});
    if (values.password !== values.confirmPassword) {
      setFieldErrors({ confirmPassword: "Passwords do not match." });
      return;
    }

    setBusy(true);
    try {
      await register(values);
      navigate("/tenants", { replace: true });
    } catch (requestError) {
      setError(requestError.message || "Could not create your account.");
      if (requestError.payload && typeof requestError.payload === "object") {
        setFieldErrors(Object.fromEntries(Object.entries(requestError.payload).map(([key, value]) => [key, Array.isArray(value) ? value[0] : value])));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="w-full max-w-[440px] rounded-xl border border-line bg-panel p-6 sm:p-8">
      <div className="mb-5">
        <h1 className="font-display text-2xl font-semibold tracking-tight text-ink">Create your account</h1>
        <p className="mt-1 text-sm text-muted">Set up your developer workspace to manage tenants and notification events.</p>
      </div>
      {error && <Alert className="mb-4">{error}</Alert>}
      <form className="space-y-4" onSubmit={handleSubmit}>
        <Field autoComplete="username" error={fieldErrors.username} label="Username" name="username" onChange={update("username")} required value={values.username} />
        <Field autoComplete="email" error={fieldErrors.email} label="Work email" name="email" onChange={update("email")} required type="email" value={values.email} />
        <PasswordField autoComplete="new-password" error={fieldErrors.password} label="Password" name="password" onChange={update("password")} required value={values.password} />
        <PasswordField autoComplete="new-password" error={fieldErrors.confirmPassword} label="Confirm password" name="confirmPassword" onChange={update("confirmPassword")} required value={values.confirmPassword} />
        <Button className="w-full" loading={busy} type="submit">
          Create account <Icon name="arrow" size={16} />
        </Button>
      </form>
      <div className="mt-6 border-t border-line pt-5 text-center text-sm text-muted">
        Already have an account? <Link className="focus-ring rounded text-ink hover:text-brand" to="/login">Sign in</Link>
      </div>
    </section>
  );
}
