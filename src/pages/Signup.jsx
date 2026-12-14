import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Eye,
  EyeOff,
  ArrowRight,
  User,
  Mail,
  Globe2,
  Loader2,
  AlertCircle,
} from "lucide-react";
import { authApi } from "../services/api";
import { saveAuthSession } from "../utils/auth";

export default function Signup() {
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const [form, setForm] = useState({
    name: "",
    email: "",
    password: "",
    confirmPassword: "",
    language: "English",
    terms: false,
  });

  const handleChange = (e) => {
    const { name, value, checked, type } = e.target;

    setForm((previous) => ({
      ...previous,
      [name]: type === "checkbox" ? checked : value,
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (form.password !== form.confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    if (!form.terms) {
      setError("Please accept the terms to continue.");
      return;
    }

    setLoading(true);
    try {
      const response = await authApi.register({
        full_name: form.name.trim(),
        email: form.email.trim(),
        password: form.password,
        preferred_language: form.language,
      });

      saveAuthSession({
        accessToken: response.access_token,
        user: response.user,
      });
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(
        err?.message || "Could not create your account. Please try again."
      );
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

        <Link to="/login" className="nav-signup">
          Sign in <ArrowRight size={16} />
        </Link>
      </nav>

      <motion.section
        className="auth-container signup-container"
        initial={{ opacity: 0, y: 25 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
      >
        <div className="auth-logo">
          <img src="/omni-logo.svg" alt="Omni Neural Logo" />
        </div>

        <div className="auth-heading">
          <span className="eyebrow">
            <Globe2 size={14} /> ONE WORLD. MANY LANGUAGES.
          </span>
          <h1>Join <span>OMNILANG.</span></h1>
          <p>Create your account and connect beyond language barriers.</p>
        </div>

        <form className="auth-form" onSubmit={handleSubmit}>
          {error && (
            <div className="auth-error-banner" role="alert">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}

          <label>Full name</label>
          <div className="signup-input">
            <User size={17} />
            <input
              name="name"
              type="text"
              placeholder="Enter your full name"
              value={form.name}
              onChange={handleChange}
              required
            />
          </div>

          <label>Email address</label>
          <div className="signup-input">
            <Mail size={17} />
            <input
              name="email"
              type="email"
              placeholder="you@example.com"
              value={form.email}
              onChange={handleChange}
              required
            />
          </div>

          <label>Preferred language</label>
          <div className="signup-input">
            <Globe2 size={17} />
            <select
              name="language"
              value={form.language}
              onChange={handleChange}
            >
              <option>English</option>
              <option>Hindi</option>
              <option>Japanese</option>
              <option>Spanish</option>
              <option>French</option>
              <option>German</option>
              <option>Chinese</option>
            </select>
          </div>

          <label>Password</label>
          <div className="signup-input password-input">
            <input
              name="password"
              type={showPassword ? "text" : "password"}
              placeholder="Create a password"
              value={form.password}
              onChange={handleChange}
              minLength={8}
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

          <label>Confirm password</label>
          <div className="signup-input password-input">
            <input
              name="confirmPassword"
              type={showConfirm ? "text" : "password"}
              placeholder="Confirm your password"
              value={form.confirmPassword}
              onChange={handleChange}
              minLength={8}
              required
            />
            <button
              type="button"
              onClick={() => setShowConfirm(!showConfirm)}
              aria-label="Toggle confirm password visibility"
            >
              {showConfirm ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>

          <label className="remember signup-terms">
            <input
              type="checkbox"
              name="terms"
              checked={form.terms}
              onChange={handleChange}
            />
            <span>I agree to the Terms of Service and Privacy Policy.</span>
          </label>

          <button type="submit" className="auth-submit" disabled={loading}>
            {loading ? (
              <>
                <Loader2 size={18} className="camera-spin" />
                Creating account...
              </>
            ) : (
              <>
                Create account <ArrowRight size={18} />
              </>
            )}
          </button>
        </form>

        <div className="auth-switch">
          Already have an account?
          <Link to="/login"> Sign in</Link>
        </div>

        <p className="auth-footer">
          BEYOND LANGUAGE. CONNECTED BY AI.
        </p>
      </motion.section>
    </main>
  );
}
