import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { Eye, EyeOff, ArrowRight, Globe2, Loader2, AlertCircle } from "lucide-react";
import { authApi } from "../services/api";
import { saveAuthSession } from "../utils/auth";

export default function Login() {
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    const formData = new FormData(e.currentTarget);
    const email = String(formData.get("email") || "").trim();
    const password = String(formData.get("password") || "");
    const remember = Boolean(formData.get("remember"));

    if (!email || !password) {
      setError("Please enter both email and password.");
      return;
    }

    setLoading(true);
    try {
      const response = await authApi.login({ email, password });
      saveAuthSession({
        accessToken: response.access_token,
        user: response.user,
        remember,
      });
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err?.message || "Unable to sign in. Please check your credentials.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-glow glow-one" />
      <div className="auth-glow glow-two" />

      <nav className="auth-nav">
        <Link to="/" className="brand">
          <img src="/omni-logo.svg" alt="OMNILANG" />
          <span>OMNI<span className="brand-accent">LANG</span></span>
        </Link>
        <Link to="/signup" className="nav-signup">
          Create account <ArrowRight size={16} />
        </Link>
      </nav>

      <motion.section
        className="auth-container"
        initial={{ opacity: 0, y: 25 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
      >
        <div className="auth-logo">
          <img src="/omni-logo.svg" alt="Omni Neural Logo" />
        </div>

        <div className="auth-heading">
          <span className="eyebrow">
            <Globe2 size={14} /> YOUR WORLD. CONNECTED.
          </span>
          <h1>Welcome <span>back.</span></h1>
          <p>Sign in to continue your multilingual journey.</p>
        </div>

        <form className="auth-form" onSubmit={handleSubmit}>
          {error && (
            <div className="auth-error-banner" role="alert">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}

          <label>Email address</label>
          <input
            name="email"
            type="email"
            placeholder="you@example.com"
            required
          />

          <div className="password-label">
            <label>Password</label>
            <a href="#forgot">Forgot password?</a>
          </div>

          <div className="password-input">
            <input
              name="password"
              type={showPassword ? "text" : "password"}
              placeholder="Enter your password"
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              aria-label="Toggle password visibility"
            >
              {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>

          <label className="remember">
            <input type="checkbox" name="remember" />
            <span>Remember me</span>
          </label>

          <button type="submit" className="auth-submit" disabled={loading}>
            {loading ? (
              <>
                <Loader2 size={18} className="camera-spin" />
                Signing in...
              </>
            ) : (
              <>
                Sign in <ArrowRight size={18} />
              </>
            )}
          </button>
        </form>

        <div className="auth-switch">
          Don't have an account?
          <Link to="/signup"> Create account</Link>
        </div>

        <p className="auth-footer">
          BEYOND LANGUAGE. CONNECTED BY AI.
        </p>
      </motion.section>
    </main>
  );
}
