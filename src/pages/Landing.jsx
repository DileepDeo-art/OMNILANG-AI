
import { useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  ArrowRight,
  ArrowUpRight,
  Globe2,
  Languages,
  Mic,
  Sparkles,
  Volume2,
  Zap,
  ShieldCheck,
  MessageSquareText,
  ChevronDown,
  Menu,
  X,
} from "lucide-react";

const languages = [
  "English",
  "Hindi",
  "Spanish",
  "French",
  "Japanese",
  "German",
];

export default function Landing() {
  const [mobileMenu, setMobileMenu] = useState(false);
  const [sourceLanguage, setSourceLanguage] = useState("English");
  const [targetLanguage, setTargetLanguage] = useState("Hindi");
  const [input, setInput] = useState(
    "Technology brings people closer, no matter where they are."
  );

  const translations = {
    Hindi: "तकनीक लोगों को करीब लाती है, चाहे वे कहीं भी हों।",
    Spanish: "La tecnología acerca a las personas, estén donde estén.",
    French: "La technologie rapproche les gens, où qu'ils soient.",
    Japanese: "テクノロジーは、どこにいても人々を近づけます。",
    German: "Technologie bringt Menschen näher zusammen, egal wo sie sind.",
    English: "Technology brings people closer, no matter where they are.",
  };

  const translatedText =
    targetLanguage === sourceLanguage
      ? input
      : translations[targetLanguage] || translations.Hindi;

  return (
    <main className="landing-page">

      {/* NAVBAR */}
      <nav className="landing-nav">
        <Link to="/" className="landing-logo">
          <img src="/omni-logo.svg" alt="Omnilang" />
          <span>OMNI<span>LANG</span></span>
        </Link>

        <div className={`nav-links ${mobileMenu ? "nav-open" : ""}`}>
          <a href="#features" onClick={() => setMobileMenu(false)}>Features</a>
          <a href="#how-it-works" onClick={() => setMobileMenu(false)}>How it works</a>
          <a href="#about" onClick={() => setMobileMenu(false)}>About</a>

          <div className="mobile-nav-actions">
            <Link to="/login" className="nav-login">Log in</Link>
            <Link to="/signup" className="nav-signup">Get started <ArrowUpRight size={15}/></Link>
          </div>
        </div>

        <div className="nav-actions">
          <Link to="/login" className="nav-login">Log in</Link>
          <Link to="/signup" className="nav-signup">
            Get started <ArrowUpRight size={15}/>
          </Link>
        </div>

        <button
          className="mobile-menu-btn"
          onClick={() => setMobileMenu(!mobileMenu)}
          aria-label="Toggle navigation"
        >
          {mobileMenu ? <X /> : <Menu />}
        </button>
      </nav>

      {/* HERO */}
      <section className="landing-hero">

        <div className="hero-glow hero-glow-one" />
        <div className="hero-glow hero-glow-two" />
        <div className="hero-grid" />

        <motion.div
          className="hero-content"
          initial={{ opacity: 0, y: 35 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9 }}
        >
          <div className="hero-eyebrow">
            <span className="status-dot" />
            AI-POWERED COMMUNICATION PLATFORM
          </div>

          <h1>
            Beyond language.
            <br />
            <span>Connected by AI.</span>
          </h1>

          <p className="hero-description">
            Break language barriers with intelligent translation,
            real-time voice communication and context-aware AI.
            Communicate naturally with the world.
          </p>

          <div className="hero-buttons">
            <Link to="/signup" className="hero-primary-btn">
              Explore OMNILANG <ArrowRight size={18}/>
            </Link>

            <a href="#features" className="hero-secondary-btn">
              Discover features <ArrowUpRight size={17}/>
            </a>
          </div>

          <div className="hero-trust">
            <div className="trust-icon">
              <ShieldCheck size={17}/>
            </div>
            <span>Built for natural, context-aware communication</span>
          </div>
        </motion.div>

        {/* TRANSLATION INTERFACE */}
        <motion.div
          className="hero-visual"
          initial={{ opacity: 0, y: 40, scale: 0.95 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ duration: 1, delay: 0.2 }}
        >
          <div className="visual-topbar">
            <div className="visual-window-dots">
              <i/><i/><i/>
            </div>
            <span>OMNILANG INTELLIGENCE</span>
            <div className="visual-live">
              <span/> LIVE PREVIEW
            </div>
          </div>

          <div className="translation-heading">
            <div>
              <span className="small-label">TRANSLATION ENGINE</span>
              <h3>Understand the world.</h3>
            </div>
            <div className="translation-icon">
              <Languages size={22}/>
            </div>
          </div>

          <div className="language-selectors">
            <label>
              <span>FROM</span>
              <div>
                <Globe2 size={16}/>
                <select
                  value={sourceLanguage}
                  onChange={(e) => setSourceLanguage(e.target.value)}
                >
                  {languages.map((lang) => (
                    <option key={lang}>{lang}</option>
                  ))}
                </select>
                <ChevronDown size={14}/>
              </div>
            </label>

            <div className="language-connector">
              <ArrowRight size={18}/>
            </div>

            <label>
              <span>TO</span>
              <div>
                <Globe2 size={16}/>
                <select
                  value={targetLanguage}
                  onChange={(e) => setTargetLanguage(e.target.value)}
                >
                  {languages.map((lang) => (
                    <option key={lang}>{lang}</option>
                  ))}
                </select>
                <ChevronDown size={14}/>
              </div>
            </label>
          </div>

          <div className="translation-box">
            <div className="translation-box-header">
              <span>YOUR MESSAGE</span>
              <span className="language-indicator">{sourceLanguage}</span>
            </div>

            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Enter something to translate..."
              rows={3}
            />

            <div className="translation-box-footer">
              <span><MessageSquareText size={14}/> Context-aware preview</span>
              <span>{input.length} characters</span>
            </div>
          </div>

          <div className="translation-result">
            <div className="translation-box-header">
              <span>TRANSLATION PREVIEW</span>
              <span className="ai-indicator"><Sparkles size={13}/> AI PREVIEW</span>
            </div>

            <p>{translatedText}</p>

            <div className="translation-result-footer">
              <span>{targetLanguage}</span>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(translatedText);
                }}
                className="copy-preview"
              >
                Copy translation
              </button>
            </div>
          </div>

          <div className="visual-bottom">
            <div><Zap size={14}/> Intelligent language interface</div>
            <div><Volume2 size={14}/> Voice features planned</div>
          </div>
        </motion.div>

        <div className="hero-bottom-label">
          <span>01 / LANGUAGE INTELLIGENCE</span>
          <span>SCROLL TO EXPLORE ↓</span>
        </div>
      </section>

      {/* FEATURES */}
      <section className="landing-features" id="features">
        <div className="section-heading">
          <span className="section-eyebrow">THE OMNILANG ECOSYSTEM</span>
          <h2>
            Communication without
            <span> boundaries.</span>
          </h2>
          <p>
            A connected set of AI-powered tools designed to make
            multilingual communication simpler.
          </p>
        </div>

        <div className="feature-grid">
          <FeatureCard
            icon={<Languages/>}
            number="01"
            title="Smart Translation"
            description="Translate messages with language detection and context-aware understanding."
          />
          <FeatureCard
            icon={<Mic/>}
            number="02"
            title="Live Voice Bridge"
            description="A planned two-way voice experience for more natural multilingual conversations."
          />
          <FeatureCard
            icon={<Globe2/>}
            number="03"
            title="Visual Intelligence"
            description="Explore text recognition and translation from images and camera input."
          />
          <FeatureCard
            icon={<Sparkles/>}
            number="04"
            title="Cultural Intelligence"
            description="Go beyond literal words with tone, context and cultural nuance."
          />
        </div>
      </section>

      {/* ABOUT */}
      <section className="landing-about" id="about">
        <div className="about-orb">
          <img src="/omni-logo.svg" alt="Omnilang neural identity"/>
          <div className="orb-ring orb-ring-one"/>
          <div className="orb-ring orb-ring-two"/>
        </div>

        <div className="about-content">
          <span className="section-eyebrow">ONE CONNECTED EXPERIENCE</span>
          <h2>
            Different languages.
            <br/>
            <span>One understanding.</span>
          </h2>
          <p>
            OMNILANG aims to bring text, voice and visual translation
            into one intelligent communication platform.
          </p>
          <Link to="/signup" className="about-link">
            Be part of the journey <ArrowUpRight size={17}/>
          </Link>
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section className="landing-how" id="how-it-works">
        <div className="section-heading">
          <span className="section-eyebrow">SIMPLE BY DESIGN</span>
          <h2>How it <span>works.</span></h2>
        </div>

        <div className="steps-grid">
          <Step number="01" title="Choose your languages" description="Select the languages you want to communicate between."/>
          <Step number="02" title="Share your message" description="Enter text and explore the translation preview."/>
          <Step number="03" title="Connect with the world" description="Understand the message and continue the conversation."/>
        </div>
      </section>

      {/* CTA */}
      <section className="landing-cta">
        <div className="cta-glow"/>
        <span className="section-eyebrow">YOUR WORLD. WITHOUT BORDERS.</span>
        <h2>
          Let understanding
          <br/>
          <span>travel further.</span>
        </h2>
        <p>Start exploring a more connected way to communicate.</p>
        <Link to="/signup" className="hero-primary-btn">
          Get started with OMNILANG <ArrowRight size={18}/>
        </Link>
      </section>

      {/* FOOTER */}
      <footer className="landing-footer">
        <Link to="/" className="landing-logo">
          <img src="/omni-logo.svg" alt=""/>
          <span>OMNI<span>LANG</span></span>
        </Link>

        <p>Beyond Language. Connected by AI.</p>

        <span>© 2026 OMNILANG. Built for better communication.</span>
      </footer>

    </main>
  );
}

function FeatureCard({ icon, number, title, description }) {
  return (
    <motion.div
      className="feature-card"
      whileHover={{ y: -7 }}
      transition={{ duration: 0.25 }}
    >
      <div className="feature-card-top">
        <div className="feature-icon">{icon}</div>
        <span>{number}</span>
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
      <ArrowUpRight className="feature-arrow" size={19}/>
    </motion.div>
  );
}

function Step({ number, title, description }) {
  return (
    <div className="step-card">
      <span>{number}</span>
      <div className="step-line"/>
      <h3>{title}</h3>
      <p>{description}</p>
    </div>
  );
}
