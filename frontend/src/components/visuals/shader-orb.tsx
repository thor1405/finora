"use client";

import { useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";

/**
 * FINORA's signature visual: a ray-marched-looking financial orb rendered by a
 * single fragment shader (raw WebGL, no three.js payload). Flowing bands of
 * emerald / teal / violet suggest money in motion; the key light follows the
 * cursor. Rendering pauses off-screen and on hidden tabs, adapts pixel ratio to
 * the motion mode, and falls back to a static CSS orb for reduced motion or
 * when WebGL is unavailable.
 */

const VERT = `attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}`;

const FRAG = `
precision highp float;
uniform vec2 uRes; uniform float uTime; uniform vec2 uMouse; uniform float uDark;
// Compact 3D value noise
float h(vec3 p){p=fract(p*.3183099+.1);p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
float n(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);
 return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),
            mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm(vec3 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*n(p);p*=2.03;a*=.5;}return s;}
void main(){
  vec2 uv=(gl_FragCoord.xy-.5*uRes)/min(uRes.x,uRes.y);
  float r=.36; float d=length(uv);
  vec3 emerald=vec3(.16,.86,.6), teal=vec3(.25,.78,.86), violet=vec3(.55,.42,.95);
  vec3 col=vec3(0.); float alpha=0.;
  // soft outer halo
  float halo=exp(-6.*max(d-r,0.))*smoothstep(r+.35,r,d);
  col+=mix(teal,emerald,.5)*halo*.22; alpha+=halo*.35;
  if(d<r){
    float z=sqrt(r*r-d*d); vec3 nrm=normalize(vec3(uv,z));
    vec3 L=normalize(vec3(uMouse*.9,.85));
    float diff=max(dot(nrm,L),0.);
    float fres=pow(1.-nrm.z,2.6);
    float t=uTime*.07;
    vec3 q=nrm*2.2+vec3(t,t*.6,-t*.4);
    float f=fbm(q+fbm(q*1.7+t)*1.3);
    float bands=smoothstep(.35,.75,sin(f*9.+nrm.y*4.+uTime*.25)*.5+.5);
    vec3 base=mix(emerald,teal,smoothstep(.2,.8,f));
    base=mix(base,violet,smoothstep(.55,.95,nrm.x*.5+.5)*.45);
    vec3 body=mix(vec3(.02,.05,.07),base,.25+.55*bands*diff);
    body+=base*fres*1.2;
    body+=pow(max(dot(reflect(-L,nrm),vec3(0,0,1)),0.),28.)*.55;
    float edge=smoothstep(r,r-.006,d);
    col=mix(col,body,edge); alpha=max(alpha,edge);
  }
  // light theme: lift blacks slightly so the orb sits on paper
  col=mix(col,col+vec3(.04),1.-uDark);
  gl_FragColor=vec4(col*alpha,alpha);
}`;

function compile(gl: WebGLRenderingContext, type: number, src: string) {
  const s = gl.createShader(type)!;
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader error");
  return s;
}

let webglSupport: boolean | undefined;
function detectWebGL(): boolean {
  if (webglSupport === undefined) {
    try {
      webglSupport = !!document.createElement("canvas").getContext("webgl");
    } catch {
      webglSupport = false;
    }
  }
  return webglSupport;
}
const noopSubscribe = () => () => {};

export function ShaderOrb({ className }: { className?: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const motionMode = useUi((s) => s.motionMode);
  const reduced = useReducedMotion();
  // Server snapshot assumes support; the client value is read once, cached.
  const webgl = useSyncExternalStore(noopSubscribe, detectWebGL, () => true);
  const [shaderFailed, setShaderFailed] = useState(false);
  const fallback = motionMode === "minimal" || !!reduced || !webgl || shaderFailed;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || fallback) return;
    const gl = canvas.getContext("webgl", { premultipliedAlpha: true, antialias: false, alpha: true });
    if (!gl) return;
    let prog: WebGLProgram;
    try {
      prog = gl.createProgram()!;
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, VERT));
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, FRAG));
      gl.linkProgram(prog);
      gl.useProgram(prog);
    } catch {
      // Driver rejected the shader: report asynchronously and show the CSS orb.
      const id = requestAnimationFrame(() => setShaderFailed(true));
      return () => cancelAnimationFrame(id);
    }
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const uRes = gl.getUniformLocation(prog, "uRes");
    const uTime = gl.getUniformLocation(prog, "uTime");
    const uMouse = gl.getUniformLocation(prog, "uMouse");
    const uDark = gl.getUniformLocation(prog, "uDark");

    // Adaptive quality: cap device pixel ratio by mode and by core count.
    const lowPower = (navigator.hardwareConcurrency ?? 4) <= 4;
    const maxDpr = motionMode === "cinematic" && !lowPower ? 2 : 1.25;
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, maxDpr);
      const { width, height } = canvas.getBoundingClientRect();
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
      gl.viewport(0, 0, canvas.width, canvas.height);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);

    const mouse = { x: -0.4, y: 0.5, tx: -0.4, ty: 0.5 };
    const onMove = (e: PointerEvent) => {
      mouse.tx = (e.clientX / window.innerWidth) * 2 - 1;
      mouse.ty = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    window.addEventListener("pointermove", onMove, { passive: true });

    let visible = true;
    const io = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) loop();
    });
    io.observe(canvas);

    let raf = 0;
    const start = performance.now();
    function frame() {
      raf = 0;
      if (!visible || document.hidden) return;
      mouse.x += (mouse.tx - mouse.x) * 0.04;
      mouse.y += (mouse.ty - mouse.y) * 0.04;
      gl!.uniform2f(uRes, canvas!.width, canvas!.height);
      gl!.uniform1f(uTime, (performance.now() - start) / 1000);
      gl!.uniform2f(uMouse, mouse.x, mouse.y);
      gl!.uniform1f(uDark, document.documentElement.dataset.theme === "light" ? 0 : 1);
      gl!.drawArrays(gl!.TRIANGLES, 0, 3);
      raf = requestAnimationFrame(frame);
    }
    function loop() {
      if (!raf) raf = requestAnimationFrame(frame);
    }
    const onVis = () => !document.hidden && loop();
    document.addEventListener("visibilitychange", onVis);
    loop();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("visibilitychange", onVis);
      // Free GPU resources but keep the context: re-running the effect (e.g. a
      // motion-mode change) reuses this canvas, and a lost context cannot draw.
      gl.deleteBuffer(buf);
      gl.deleteProgram(prog);
    };
  }, [motionMode, fallback]);

  return (
    <div className={cn("relative aspect-square", className)} aria-hidden="true">
      {fallback && (
        <div
          className="absolute inset-[14%] rounded-full"
          style={{
            background:
              "radial-gradient(circle at 35% 30%, oklch(from var(--teal) l c h / .9), oklch(from var(--accent) calc(l - .2) c h) 55%, var(--bg-sunken) 100%)",
            boxShadow: "0 0 120px -10px oklch(from var(--accent) l c h / .35)",
          }}
        />
      )}
      {/* Canvas stays mounted so switching motion mode can re-enable WebGL. */}
      <canvas ref={canvasRef} className={cn("absolute inset-0 size-full", fallback && "invisible")} />
    </div>
  );
}
