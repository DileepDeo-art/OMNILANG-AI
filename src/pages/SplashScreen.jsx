
import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";

export default function SplashScreen({ onComplete }) {
  const canvasRef = useRef(null);
  const [assembled, setAssembled] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animationFrame;
    let particles = [];
    let ambient = [];
    let width = window.innerWidth;
    let height = window.innerHeight;
    let startTime = null;
    let destroyed = false;

    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;

    const logo = new Image();

    // Canvas sizing
    const resize = () => {
      width = window.innerWidth;
      height = window.innerHeight;

      const dpr = Math.min(window.devicePixelRatio || 1, 2);

      canvas.width = width * dpr;
      canvas.height = height * dpr;

      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    // Generate particles from actual logo pixels
    const createParticles = () => {
      const offscreen = document.createElement("canvas");
      const offCtx = offscreen.getContext("2d");

      const sourceSize = 300;

      offscreen.width = sourceSize;
      offscreen.height = sourceSize;

      offCtx.clearRect(0, 0, sourceSize, sourceSize);
      offCtx.drawImage(logo, 0, 0, sourceSize, sourceSize);

      const imageData = offCtx.getImageData(
        0,
        0,
        sourceSize,
        sourceSize
      );

      const pixels = imageData.data;
      const candidates = [];

      for (let y = 0; y < sourceSize; y += 2) {
        for (let x = 0; x < sourceSize; x += 2) {
          const index = (y * sourceSize + x) * 4;

          if (pixels[index + 3] > 65) {
            candidates.push({
              x,
              y,
              r: pixels[index],
              g: pixels[index + 1],
              b: pixels[index + 2],
            });
          }
        }
      }

      const step = Math.max(
        1,
        Math.ceil(candidates.length / 950)
      );

      const selected = candidates.filter(
        (_, i) => i % step === 0
      );

      const logoSize = Math.min(260, width * 0.52);

      const logoX = width / 2 - logoSize / 2;
      const logoY = height * 0.43 - logoSize / 2;

      particles = selected.map((pixel) => {
        const targetX =
          logoX + (pixel.x / sourceSize) * logoSize;

        const targetY =
          logoY + (pixel.y / sourceSize) * logoSize;

        return {
          x: Math.random() * width,
          y: Math.random() * height,

          startX: Math.random() * width,
          startY: Math.random() * height,

          targetX,
          targetY,

          size: Math.random() * 1.8 + 0.8,
          delay: Math.random() * 0.75,

          color: `rgb(${pixel.r}, ${pixel.g}, ${pixel.b})`,
          phase: Math.random() * Math.PI * 2,
        };
      });

      // Background particles
      ambient = Array.from({ length: 110 }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        size: Math.random() * 1.4 + 0.3,
        speed: Math.random() * 0.5 + 0.15,
        alpha: Math.random() * 0.5 + 0.1,
      }));
    };

    // Main animation loop
    const draw = (timestamp) => {
      if (destroyed) return;

      if (!startTime) startTime = timestamp;

      const elapsed = (timestamp - startTime) / 1000;

      ctx.clearRect(0, 0, width, height);

      // Ambient background particles
      ambient.forEach((p) => {
        p.y -= p.speed * 0.3;

        if (p.y < 0) p.y = height;

        ctx.beginPath();
        ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);

        ctx.fillStyle = `rgba(103,232,249,${p.alpha})`;
        ctx.fill();
      });

      ctx.globalCompositeOperation = "lighter";

      // Logo reconstruction
      particles.forEach((p) => {
        const progress = Math.max(
          0,
          Math.min(1, (elapsed - p.delay) / 2.15)
        );

        const ease = 1 - Math.pow(1 - progress, 4);

        const currentX =
          p.startX + (p.targetX - p.startX) * ease;

        const currentY =
          p.startY + (p.targetY - p.startY) * ease;

        const movement = (1 - ease) * 18;

        const waveX =
          Math.sin(elapsed * 3 + p.phase) * movement;

        const waveY =
          Math.cos(elapsed * 3 + p.phase) * movement;

        const x = currentX + waveX;
        const y = currentY + waveY;

        // Particle trails
        if (progress < 0.92 && progress > 0.02) {
          ctx.beginPath();
          ctx.moveTo(x, y);

          ctx.lineTo(
            x + (p.startX - p.targetX) * 0.045,
            y + (p.startY - p.targetY) * 0.045
          );

          ctx.strokeStyle =
            `rgba(34,211,238,${0.18 * (1 - progress)})`;

          ctx.lineWidth = 1.2;
          ctx.stroke();
        }

        // Particle core
        ctx.beginPath();
        ctx.arc(x, y, p.size, 0, Math.PI * 2);

        ctx.fillStyle = p.color;
        ctx.globalAlpha = Math.min(1, progress * 2 + 0.1);
        ctx.fill();

        // Particle glow
        if (progress < 0.95) {
          ctx.beginPath();
          ctx.arc(x, y, p.size * 3.2, 0, Math.PI * 2);

          ctx.fillStyle = "rgba(34,211,238,0.12)";
          ctx.fill();
        }

        ctx.globalAlpha = 1;
      });

      ctx.globalCompositeOperation = "source-over";

      animationFrame = requestAnimationFrame(draw);
    };

    // Initialize canvas
    resize();

    // Logo loading
    logo.onload = () => {
      if (destroyed) return;

      createParticles();
      animationFrame = requestAnimationFrame(draw);
    };

    logo.onerror = () => {
      console.error("Could not load /omni-logo.svg");
    };

    logo.src = "/omni-logo.svg";

    // Responsive resize
    const handleResize = () => {
      resize();
      startTime = null;

      if (logo.complete && logo.naturalWidth > 0) {
        createParticles();
      }
    };

    window.addEventListener("resize", handleResize);

    // Brand reveal and navigation
    const revealTimer = setTimeout(
      () => setAssembled(true),
      reducedMotion ? 100 : 3000
    );

    const completeTimer = setTimeout(
      onComplete,
      reducedMotion ? 1200 : 4800
    );

    // Cleanup
    return () => {
      destroyed = true;

      cancelAnimationFrame(animationFrame);

      clearTimeout(revealTimer);
      clearTimeout(completeTimer);

      window.removeEventListener("resize", handleResize);
    };
  }, [onComplete]);

  return (
    <motion.main
      className="splash-screen"
      initial={{ opacity: 1 }}
      exit={{
        opacity: 0,
        scale: 1.05,
        filter: "blur(16px)",
      }}
      transition={{
        duration: 0.8,
        ease: "easeInOut",
      }}
    >
      <div className="splash-grid" />
      <div className="splash-vignette" />

      <div className="splash-energy energy-one" />
      <div className="splash-energy energy-two" />

      {/* Only particle-generated logo */}
      <canvas
        ref={canvasRef}
        className="particle-canvas"
      />

      {/* Brand reveal */}
      <div className="splash-content">
        <motion.div
          className="splash-brand"
          initial={{
            opacity: 0,
            y: 25,
            letterSpacing: "15px",
          }}
          animate={
            assembled
              ? {
                  opacity: 1,
                  y: 0,
                  letterSpacing: "5px",
                }
              : {
                  opacity: 0,
                  y: 25,
                  letterSpacing: "15px",
                }
          }
          transition={{
            duration: 0.8,
            delay: 0.15,
          }}
        >
          OMNI<span>LANG</span>
        </motion.div>

        <motion.p
          className="splash-tagline"
          initial={{ opacity: 0, y: 10 }}
          animate={
            assembled
              ? { opacity: 1, y: 0 }
              : { opacity: 0, y: 10 }
          }
          transition={{
            duration: 0.8,
            delay: 0.35,
          }}
        >
          BEYOND LANGUAGE. CONNECTED BY AI.
        </motion.p>
      </div>

      {/* Reconstruction status */}
      <motion.div
        className="splash-bottom"
        animate={{
          opacity: assembled ? 0 : 1,
        }}
        transition={{ duration: 0.4 }}
      >
        <span>RECONSTRUCTING NEURAL IDENTITY</span>

        <div className="splash-mini-line">
          <motion.div
            initial={{ width: "0%" }}
            animate={{ width: "100%" }}
            transition={{
              duration: 3,
              ease: "easeInOut",
            }}
          />
        </div>
      </motion.div>

      <div className="splash-corner">
        OMNILANG SYSTEMS · 2026
      </div>
    </motion.main>
  );
}
