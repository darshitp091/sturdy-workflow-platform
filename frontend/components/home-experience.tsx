"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";

import { Brand, BrandMark, SiteFooter } from "@/components/site-chrome";
import { PublicAccountActions } from "@/components/public-account-actions";
import { ProductCopilot } from "@/components/product-copilot";

type WorkflowStep = { id: string; x: number; y: number };

const startingSteps: WorkflowStep[] = [
  { id: "trigger", x: 5, y: 29 },
  { id: "transform", x: 37, y: 42 },
  { id: "action", x: 70, y: 32 },
];

const stepContent = {
  trigger: { label: "Trigger", title: "Manual run starts", icon: "↳" },
  transform: { label: "Set a value", title: "Set lead priority", icon: "✳" },
  action: { label: "Action", title: "Add follow-up note", icon: "↗" },
};

const hillStill = "https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261204_011841_525d6bab-30c3-4351-8bc6-64494d1c6e19.png&w=1600&q=88";
const hillVideo = "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20261204_012027_448324b2-f1f7-48a8-8981-0699adc017d7.mp4";
const cardHill = "https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261204_011352_4b303e86-b02b-4b54-b032-b156a30b93df.png&w=1600&q=88";
const cardGrass = "https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261204_011418_dc4d707b-fbde-44d3-8e67-c8d60191cc44.png&w=1800&q=88";

function GrassHills() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false });
    if (!gl) {
      canvas.parentElement?.classList.add("grass-fallback");
      return;
    }

    const vertexSource = `
      attribute vec2 a_position;
      varying vec2 v_uv;
      void main() {
        v_uv = (a_position + 1.0) * 0.5;
        gl_Position = vec4(a_position, 0.0, 1.0);
      }
    `;
    const fragmentSource = `
      precision mediump float;
      uniform sampler2D u_texture;
      uniform vec2 u_uvScale;
      varying vec2 v_uv;
      void main() {
        vec2 uv = (v_uv - 0.5) * u_uvScale + 0.5;
        vec4 color = texture2D(u_texture, uv);
        float blue = color.b - max(color.r, color.g);
        float alpha = 1.0 - smoothstep(0.05, 0.26, blue);
        color.b = min(color.b, max(color.r, color.g) + 0.02);
        gl_FragColor = vec4(color.rgb * alpha, alpha);
      }
    `;

    const compileShader = (type: number, source: string) => {
      const shader = gl.createShader(type);
      if (!shader) return null;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        gl.deleteShader(shader);
        return null;
      }
      return shader;
    };

    const vertexShader = compileShader(gl.VERTEX_SHADER, vertexSource);
    const fragmentShader = compileShader(gl.FRAGMENT_SHADER, fragmentSource);
    if (!vertexShader || !fragmentShader) {
      canvas.parentElement?.classList.add("grass-fallback");
      return;
    }

    const program = gl.createProgram();
    if (!program) {
      canvas.parentElement?.classList.add("grass-fallback");
      return;
    }
    gl.attachShader(program, vertexShader);
    gl.attachShader(program, fragmentShader);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      canvas.parentElement?.classList.add("grass-fallback");
      return;
    }

    const vertices = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
    gl.useProgram(program);
    const position = gl.getAttribLocation(program, "a_position");
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
    const texture = gl.createTexture();
    if (!texture) {
      canvas.parentElement?.classList.add("grass-fallback");
      return;
    }
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.uniform1i(gl.getUniformLocation(program, "u_texture"), 0);
    const uvScale = gl.getUniformLocation(program, "u_uvScale");
    let imageReady = false;
    let imageAspect = 2.33;
    let videoAspect = 2.33;
    let videoReady = false;
    let targetFrame = 0.48;
    let lastSeekAt = 0;
    let frameId = 0;
    let stillSource: HTMLImageElement | null = null;
    let video: HTMLVideoElement | null = null;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const upload = (source: HTMLImageElement | HTMLVideoElement) => {
      try {
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, 1);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
        return true;
      } catch {
        return false;
      }
    };

    const draw = (now: number) => {
      const bounds = canvas.getBoundingClientRect();
      const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
      const width = Math.max(1, Math.round(bounds.width * ratio));
      const height = Math.max(1, Math.round(bounds.height * ratio));
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      gl.viewport(0, 0, width, height);

      if (video && videoReady && !reducedMotion && now - lastSeekAt > 150) {
        const duration = Number.isFinite(video.duration) ? video.duration : 5;
        const nextTime = Math.min(duration - 0.05, Math.max(0, targetFrame * duration));
        if (Math.abs(video.currentTime - nextTime) > 0.24) {
          video.currentTime = nextTime;
          lastSeekAt = now;
        }
      }

      let sourceAspect = imageAspect;
      if (video && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && video.videoWidth > 0 && !reducedMotion) {
        if (upload(video)) sourceAspect = videoAspect;
      } else if (stillSource && imageReady) {
        upload(stillSource);
      }

      const canvasAspect = width / height;
      let scaleX = 1;
      let scaleY = 1;
      if (sourceAspect > canvasAspect) scaleX = canvasAspect / sourceAspect;
      else scaleY = sourceAspect / canvasAspect;
      gl.uniform2f(uvScale, scaleX, scaleY);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      frameId = window.requestAnimationFrame(draw);
    };

    const still = new Image();
    still.crossOrigin = "anonymous";
    still.onload = () => {
      stillSource = still;
      imageAspect = still.naturalWidth / still.naturalHeight;
      imageReady = true;
    };
    still.src = hillStill;

    if (!reducedMotion) {
      video = document.createElement("video");
      video.crossOrigin = "anonymous";
      video.muted = true;
      video.playsInline = true;
      video.preload = "auto";
      video.src = hillVideo;
      video.addEventListener("loadedmetadata", () => {
        if (video && video.videoWidth && video.videoHeight) videoAspect = video.videoWidth / video.videoHeight;
      });
      video.addEventListener("loadeddata", () => { videoReady = true; });
      video.addEventListener("error", () => { videoReady = false; });
      video.load();
    }

    const pointerMove = (event: globalThis.PointerEvent) => {
      targetFrame = Math.max(0, Math.min(1, event.clientX / window.innerWidth));
    };
    window.addEventListener("pointermove", pointerMove);
    frameId = window.requestAnimationFrame(draw);

    return () => {
      window.cancelAnimationFrame(frameId);
      window.removeEventListener("pointermove", pointerMove);
      still.src = "";
      if (video) {
        video.pause();
        video.removeAttribute("src");
        video.load();
      }
      gl.deleteTexture(texture);
      gl.deleteBuffer(vertices);
      gl.deleteProgram(program);
      gl.deleteShader(vertexShader);
      gl.deleteShader(fragmentShader);
    };
  }, []);

  return <canvas className="grass-canvas" ref={canvasRef} aria-hidden="true" />;
}

function DashboardPreview() {
  const canvasRef = useRef<HTMLDivElement>(null);
  const dragOffset = useRef({ x: 0, y: 0 });
  const saveTimer = useRef<number | null>(null);
  const [steps, setSteps] = useState(startingSteps);
  const [zoom, setZoom] = useState(0.8);
  const [published, setPublished] = useState(false);
  const [dragged, setDragged] = useState(false);
  const [saved, setSaved] = useState("Saved just now");

  const save = () => {
    setSaved("Saving…");
    if (saveTimer.current !== null) window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => setSaved("Saved just now"), 700);
  };

  const moveStep = (event: ReactPointerEvent<HTMLButtonElement>, stepId: string) => {
    if (event.buttons !== 1 || !canvasRef.current) return;
    const bounds = canvasRef.current.getBoundingClientRect();
    const current = steps.find((step) => step.id === stepId);
    if (!current) return;
    const visibleLeft = bounds.left + bounds.width * (1 - zoom) / 2;
    const visibleTop = bounds.top + bounds.height * (1 - zoom) / 2;
    const x = Math.max(2, Math.min(75, ((event.clientX - visibleLeft - dragOffset.current.x * zoom) / (bounds.width * zoom)) * 100));
    const y = Math.max(12, Math.min(88, ((event.clientY - visibleTop - dragOffset.current.y * zoom) / (bounds.height * zoom)) * 100));
    setSteps((items) => items.map((step) => step.id === stepId ? { ...step, x, y } : step));
    setDragged(true);
  };

  const startDrag = (event: ReactPointerEvent<HTMLButtonElement>, step: WorkflowStep) => {
    if (!canvasRef.current) return;
    const bounds = canvasRef.current.getBoundingClientRect();
    const visibleLeft = bounds.left + bounds.width * (1 - zoom) / 2;
    const visibleTop = bounds.top + bounds.height * (1 - zoom) / 2;
    dragOffset.current = {
      x: (event.clientX - visibleLeft) / zoom - bounds.width * (step.x / 100),
      y: (event.clientY - visibleTop) / zoom - bounds.height * (step.y / 100),
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const moveWithKeyboard = (event: KeyboardEvent<HTMLButtonElement>, stepId: string) => {
    const delta = event.shiftKey ? 5 : 2;
    const directions: Record<string, [number, number]> = {
      ArrowLeft: [-delta, 0], ArrowRight: [delta, 0], ArrowUp: [0, -delta], ArrowDown: [0, delta],
    };
    const direction = directions[event.key];
    if (!direction) return;
    event.preventDefault();
    setSteps((items) => items.map((step) => step.id === stepId ? {
      ...step,
      x: Math.max(2, Math.min(75, step.x + direction[0])),
      y: Math.max(12, Math.min(88, step.y + direction[1])),
    } : step));
    setDragged(true);
    save();
  };

  const reset = () => {
    setSteps(startingSteps);
    setZoom(0.8);
    setPublished(false);
    setDragged(false);
    save();
  };

  return (
    <div className="dashboard-perspective" role="group" aria-label="Interactive example workflow builder">
      <div className="dashboard-mock">
        <aside className="dash-sidebar">
          <div className="dash-brand"><BrandMark /><strong>sturdy</strong><span className="dash-collapse">⌘</span></div>
          <div className="dash-search">⌕ <span>Search…</span><kbd>⌘ F</kbd></div>
          <p className="dash-overline">Workspace</p>
          <a className="dash-nav-item" href="#use-cases"><span>▦</span> Home</a>
          <a className="dash-nav-item is-current" href="#workflow-demo"><span>⌘</span> Workflows</a>
          <a className="dash-nav-item" href="#workflow-demo"><span>◈</span> Credentials</a>
          <a className="dash-nav-item" href="#use-cases"><span>▤</span> Templates</a>
          <div className="dash-side-bottom"><span className="dash-avatar">JD</span><span><b>Jamie Doe</b><small>Personal workspace</small></span><i>⌄</i></div>
        </aside>
        <div className="dash-main">
          <div className="dash-topbar"><span>Projects <b>/</b> Revenue operations <b>/</b> <strong>Workflows</strong></span><div><button aria-label="Help">?</button><button aria-label="Notifications">♧</button><span className="dash-ai">✧ Workflow insights</span><span className="dash-avatar">JD</span></div></div>
          <div className="dash-titlebar"><div><Link href="#workflow-demo">←</Link><strong>Lead follow-up</strong><span className="dash-draft">DRAFT</span></div><div className="dash-title-actions"><span className="dash-save-state"><i />{saved}</span><span className="dash-avatars"><i>JD</i><i>MK</i><i>AL</i></span><button className="dash-save" onClick={save}>Save draft</button><button className={`dash-publish${published ? " published" : ""}`} onClick={() => setPublished((value) => !value)}>{published ? "Published ✓" : "Publish"}</button><button className="dash-more" aria-label="More workflow actions">⋮</button></div></div>
          <div className="dash-edit-area">
            <div className="dash-canvas-tools"><button aria-label="Reset workflow" onClick={reset}>↶</button><button aria-label="Undo">↷</button><span className="canvas-tools-spacer" /><button aria-label="Zoom out" onClick={() => setZoom((value) => Math.max(0.6, value - 0.1))}>−</button><span>{Math.round(zoom * 100)}%</span><button aria-label="Zoom in" onClick={() => setZoom((value) => Math.min(1.1, value + 0.1))}>＋</button></div>
            <div className="dash-canvas" id="workflow-demo" ref={canvasRef}>
              <div className="dash-canvas-inner" style={{ transform: `scale(${zoom})` }}>
                <svg className="dash-connectors" viewBox="0 0 1000 400" preserveAspectRatio="none" aria-hidden="true">
                  {steps.slice(0, 2).map((step, index) => {
                    const next = steps[index + 1];
                    const x1 = step.x * 10 + 220;
                    const y1 = step.y * 4 + 30;
                    const x2 = next.x * 10;
                    const y2 = next.y * 4 + 30;
                    const middle = (x1 + x2) / 2;
                    return <path key={step.id} d={`M ${x1} ${y1} C ${middle} ${y1}, ${middle} ${y2}, ${x2} ${y2}`} className="dash-connector-path" />;
                  })}
                </svg>
                {steps.map((step) => {
                  const content = stepContent[step.id as keyof typeof stepContent];
                  return (
                    <button
                      className={`dash-node dash-node-${step.id}`}
                      key={step.id}
                      style={{ left: `${step.x}%`, top: `${step.y}%` }}
                      onPointerDown={(event) => startDrag(event, step)}
                      onPointerMove={(event) => moveStep(event, step.id)}
                      onPointerUp={save}
                      onKeyDown={(event) => moveWithKeyboard(event, step.id)}
                      aria-label={`${content.label}: ${content.title}. Drag or use arrow keys to move.`}
                    >
                      <span className="dash-node-head"><i>{content.icon}</i><b>{content.label}</b><span>⋮</span></span>
                      <span className="dash-node-title">{content.title}</span>
                      <span className="dash-node-foot"><i /> Ready</span>
                    </button>
                  );
                })}
              </div>
              {!dragged && <span className="dash-hint">✥ Drag a step or use arrow keys</span>}
            </div>
            <aside className="dash-properties"><div className="property-title"><span>✳</span><b>Set a value</b><button aria-label="Close properties">×</button></div><label>Step name<input readOnly value="Set lead priority" /></label><label>Value type<select defaultValue="Text"><option>Text</option><option>Number</option></select></label><div className="property-next">Next step <b>↗</b></div><button className="property-add">＋ Add a step</button></aside>
          </div>
        </div>
      </div>
    </div>
  );
}

function OperationsScene() {
  return (
    <div className="operations-scene" aria-hidden="true">
      <span className="orbit-line" />
      <span className="orbit-disc orbit-main"><svg viewBox="0 0 24 24" fill="none"><path d="M4 8h16v12H4zM3 5h18v4H3zM9 12h6" /></svg></span>
      <span className="orbit-disc orbit-small"><svg viewBox="0 0 24 24" fill="none"><path d="M4 7h16v13H4zM7 4h10v3M8 11h8M8 15h5" /></svg></span>
      <span className="scene-sparkle">✦</span>
    </div>
  );
}

function FinanceScene() {
  const [active, setActive] = useState(1);
  const items = ["New form received", "Read invoice fields", "Check approval"];
  return (
    <div className="finance-scene" onPointerMove={(event) => {
      const bounds = event.currentTarget.getBoundingClientRect();
      setActive(Math.min(2, Math.max(0, Math.floor(((event.clientX - bounds.left) / bounds.width) * 3))));
    }}>
      <div className="finance-flow">
        {items.map((item, index) => <div className={`finance-step${active === index ? " is-active" : ""}`} key={item}><span>{index === 0 ? "↳" : index === 1 ? "▤" : "✓"}</span><b>{item}</b><i /></div>)}
      </div>
      <span className="finance-cursor"><i>JD</i> Approved</span>
    </div>
  );
}

function SalesScene() {
  const [progress, setProgress] = useState(0.4);
  const leads = Math.round(38 + progress * 222);
  const increase = Math.round(4 + progress * 23);
  const markerX = 8 + progress * 84;
  const markerY = 78 - progress * 57 + Math.sin(progress * Math.PI * 2) * 8;
  return (
    <div className="sales-scene" onPointerMove={(event) => {
      if (event.buttons !== 1 && event.pointerType !== "mouse") return;
      const bounds = event.currentTarget.getBoundingClientRect();
      setProgress(Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)));
    }}>
      <div className="sales-metric"><span>Illustrative lead trend</span><strong>+{increase}%</strong><small>Conversion increase</small></div>
      <svg className="sales-chart" viewBox="0 0 600 220" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="chartFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#b5f080" stopOpacity=".35" /><stop offset="1" stopColor="#b5f080" stopOpacity="0" /></linearGradient></defs>
        <path className="chart-area" d="M0 180 C70 165 80 135 140 151 S226 111 290 120 S390 76 440 92 S530 35 600 25 V220 H0Z" />
        <path className="chart-line" d="M0 180 C70 165 80 135 140 151 S226 111 290 120 S390 76 440 92 S530 35 600 25" />
        <path className="chart-guide" d={`M ${markerX * 6} ${markerY * 2.2} V 220`} />
        <circle className="chart-halo" cx={markerX * 6} cy={markerY * 2.2} r="15" />
        <circle className="chart-marker" cx={markerX * 6} cy={markerY * 2.2} r="5" />
      </svg>
      <span className="lead-count" style={{ left: `${markerX}%`, top: `${markerY}%` }}>{leads} leads</span>
      <label className="sales-range-label">Explore lead volume<input className="sales-range" aria-label="Explore lead volume and conversion trend" type="range" min="0" max="100" value={progress * 100} onChange={(event) => setProgress(Number(event.target.value) / 100)} /></label>
    </div>
  );
}

function UseCaseCard({ className, category, title, copy, image, children }: {
  className: string;
  category: string;
  title: string;
  copy: string;
  image: string;
  children: React.ReactNode;
}) {
  return (
    <article className={`use-case-card ${className}`} onPointerMove={(event) => {
      const bounds = event.currentTarget.getBoundingClientRect();
      event.currentTarget.style.setProperty("--pointer-x", `${(event.clientX - bounds.left) / bounds.width}`);
      event.currentTarget.style.setProperty("--pointer-y", `${(event.clientY - bounds.top) / bounds.height}`);
    }}>
      <div className="case-scene" style={{ backgroundImage: `linear-gradient(180deg, rgb(18 49 158 / 5%) 5%, #12319e 99%), url("${image}")` }}>{children}</div>
      <div className="case-copy"><span className="case-category">{category}</span><h3>{title}</h3><p>{copy}</p></div>
      <span className="case-glow" aria-hidden="true" />
    </article>
  );
}

function UseCases() {
  return (
    <section className="use-cases-section" id="use-cases">
      <div className="use-cases-wrap">
        <div className="use-cases-heading">
          <div><span className="use-cases-tag"><i>✳</i> Use cases</span><h2>Less chasing.<br />More work, done.</h2></div>
          <p>Bring the steps your team repeats into one clear flow. Sturdy keeps the process, its changes, and each run close together.</p>
        </div>
        <div className="use-cases-grid">
          <UseCaseCard className="case-operations" category="Business operations" title="Keep handoffs moving." copy="Route routine work from one clear step to the next, without losing the context behind it." image={cardHill}>
            <OperationsScene />
          </UseCaseCard>
          <UseCaseCard className="case-finance" category="Finance & accounting" title="Make every approval easier to follow." copy="Collect the details, check what needs attention, and leave a trace the team can review." image={cardHill}>
            <FinanceScene />
          </UseCaseCard>
          <UseCaseCard className="case-sales" category="Sales & CRM" title="Give every new lead a next step." copy="Turn an incoming request into an organized follow-up, and see how each run moved through the process." image={cardGrass}>
            <SalesScene />
          </UseCaseCard>
        </div>
        <div className="use-cases-cta"><p>Start with one repeatable process.</p><Link className="use-cases-button" href="/signup">Create your workspace <span aria-hidden="true">↗</span></Link></div>
      </div>
    </section>
  );
}

function PlatformStory() {
  return (
    <section className="platform-story" aria-labelledby="platform-story-title">
      <div className="platform-story-inner">
        <div className="platform-story-heading">
          <div>
            <p className="section-label">The workflow, end to end</p>
            <h2 id="platform-story-title">Build the flow.<br />Keep the context.</h2>
          </div>
          <p>Automation is easier to trust when the steps, the changes, and the outcome stay connected.</p>
        </div>
        <div className="platform-features">
          <article className="platform-feature">
            <span className="platform-feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M4 7h5a3 3 0 0 1 3 3v4a3 3 0 0 0 3 3h5" /><circle cx="4" cy="7" r="2" /><circle cx="12" cy="10" r="2" /><circle cx="20" cy="17" r="2" /></svg></span>
            <h3>Make the sequence visible</h3>
            <p>Lay out triggers and actions together, so teammates can follow the handoff before it runs.</p>
          </article>
          <article className="platform-feature">
            <span className="platform-feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M6 5v14M6 8h12M6 16h12" /><circle cx="6" cy="5" r="2" /><circle cx="18" cy="8" r="2" /><circle cx="18" cy="16" r="2" /></svg></span>
            <h3>Keep each change traceable</h3>
            <p>Workflow versions make it clear what changed and which definition sits behind a run.</p>
          </article>
          <article className="platform-feature">
            <span className="platform-feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M5 5v14h14M8 15l3-3 2 2 5-6" /><circle cx="18" cy="8" r="2" /></svg></span>
            <h3>Follow work through a run</h3>
            <p>Review execution status and step details without losing sight of the flow that produced them.</p>
          </article>
        </div>
        <aside className="platform-preview-note">
          <div><span>Action availability</span><p>Available steps depend on backend settings and connected accounts. The workflow editor shows which actions are ready for your workspace.</p></div>
          <Link href="/product">See what Sturdy supports <span aria-hidden="true">↗</span></Link>
        </aside>
      </div>
    </section>
  );
}

export function HomeExperience() {
  const dashboardRef = useRef<HTMLDivElement>(null);
  const tiltFrame = useRef<number | null>(null);

  const moveDashboard = (event: ReactPointerEvent<HTMLElement>) => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !dashboardRef.current) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - bounds.left) / bounds.width - 0.5;
    const y = (event.clientY - bounds.top) / bounds.height - 0.5;
    event.currentTarget.style.setProperty("--grass-x", `${x * -12}px`);
    event.currentTarget.style.setProperty("--grass-y", `${y * -5}px`);
    if (tiltFrame.current !== null) window.cancelAnimationFrame(tiltFrame.current);
    tiltFrame.current = window.requestAnimationFrame(() => {
      dashboardRef.current?.style.setProperty("--tilt-x", `${Math.max(-3, Math.min(3, x * 5))}deg`);
      dashboardRef.current?.style.setProperty("--tilt-y", `${Math.max(-2.5, Math.min(2.5, y * -5))}deg`);
    });
  };

  useEffect(() => () => {
    if (tiltFrame.current !== null) window.cancelAnimationFrame(tiltFrame.current);
  }, []);

  return (
    <main className="marketing-page sturdy-home">
      <section className="meadow-hero" onPointerMove={moveDashboard}>
        <header className="meadow-nav">
          <Brand />
          <nav aria-label="Main navigation"><Link href="/product">Product</Link><a href="#use-cases">Use cases</a><Link href="/pricing">Pricing</Link><Link href="/security">Security</Link></nav>
          <PublicAccountActions className="meadow-auth" primaryClass="meadow-start" />
        </header>
        <div className="meadow-copy">
          <p className="meadow-badge"><span><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m4 8 8-4 8 4-8 4-8-4Z" /><path d="m4 12 8 4 8-4M4 16l8 4 8-4" /></svg></span> Sturdy · Workflow automation</p>
          <h1>Make work flow.<br />See every step.</h1>
          <p>Design the handoff, follow each run, and keep workflow changes connected to the work they shape.</p>
          <div className="meadow-actions"><Link className="meadow-primary" href="/signup">Build your first workflow</Link><a className="meadow-tour" href="#workflow-demo"><span>▷</span> Explore the workflow</a></div>
          <small>7-day free trial · Payment method required · Cancel before the trial ends to avoid the first charge.</small>
        </div>
        <div className="meadow-dashboard" ref={dashboardRef}>
          <DashboardPreview />
        </div>
        <div className="meadow-grass" aria-hidden="true"><GrassHills /></div>
        <div className="team-strip" role="list" aria-label="Sturdy workflow capabilities">
          <span role="listitem">Workflow canvas</span><i aria-hidden="true" /><span role="listitem">Run history</span><i aria-hidden="true" /><span role="listitem">Version history</span>
        </div>
        <div className="meadow-edge" aria-hidden="true" />
      </section>
      <UseCases />
      <PlatformStory />
      <SiteFooter />
      <ProductCopilot surface="public" />
    </main>
  );
}