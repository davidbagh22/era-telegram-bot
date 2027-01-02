import { FRAGMENT, VERTEX } from "./shader";

export type Rgb01 = [number, number, number];

export interface Ball {
  x: number;
  y: number;
  z: number;
  r: number;
  tint: Rgb01;
  press: number;
}

export interface OrbitFrame {
  width: number;
  height: number;
  time: number;
  tilt: [number, number];
  accent: Rgb01;
  /** Exactly five: the core, then the four nodes. */
  balls: Ball[];
}

/** Developer switch: "force" draws without a GPU at full quality, "off" keeps the CSS orbit. */
const MODE_KEY = "era.orbit.3d";

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)!;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  return shader;
}

/** Some browsers hand out a CPU renderer despite the caveat flag. */
function isSoftware(gl: WebGL2RenderingContext): boolean {
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  return Boolean(info) && /swiftshader|llvmpipe|softpipe|basic render/i.test(String(gl.getParameter(info!.UNMASKED_RENDERER_WEBGL)));
}

/** Null when the phone has no real GPU path; the caller keeps the CSS orbit. */
export class OrbitRenderer {
  private readonly uniforms = new Map<string, WebGLUniformLocation | null>();
  private dpr: number;
  private slow = 0;

  private constructor(private readonly canvas: HTMLCanvasElement, private readonly gl: WebGL2RenderingContext, private readonly program: WebGLProgram, private readonly forced: boolean) {
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
  }

  static create(canvas: HTMLCanvasElement): OrbitRenderer | null {
    let mode: string | null = null;
    try { mode = localStorage.getItem(MODE_KEY); } catch { /* private mode */ }
    if (mode === "off") return null;
    const forced = mode === "force";
    const gl = canvas.getContext("webgl2", {
      alpha: true,
      antialias: false,
      depth: false,
      premultipliedAlpha: true,
      powerPreference: "low-power",
      // Software rendering would burn the CPU: fall back to CSS instead.
      failIfMajorPerformanceCaveat: !forced,
    });
    if (!gl || gl.isContextLost()) return null;
    if (!forced && isSoftware(gl)) return null;
    const program = gl.createProgram()!;
    gl.attachShader(program, compile(gl, gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(program, compile(gl, gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      console.warn("orbit3d", gl.getProgramInfoLog(program), gl.getAttachedShaders(program)?.map((s) => gl.getShaderInfoLog(s)).join("\n"));
      return null;
    }
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const a = gl.getAttribLocation(program, "a");
    gl.enableVertexAttribArray(a);
    gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
    return new OrbitRenderer(canvas, gl, program, forced);
  }

  private at(name: string): WebGLUniformLocation | null {
    if (!this.uniforms.has(name)) this.uniforms.set(name, this.gl.getUniformLocation(this.program, name));
    return this.uniforms.get(name) ?? null;
  }

  /** Lowers the resolution when frames keep arriving late; false = this GPU cannot do it at all. */
  keepsUp(ms: number): boolean {
    if (ms > 250 || this.forced) return true;
    // iOS Low Power Mode caps at 30 fps by itself, so 33 ms alone never costs more than one step.
    const crawling = ms > 42;
    this.slow = this.slow * 0.96 + (ms > 24 ? 1 : 0) * 0.04;
    if (this.slow < 0.6) return true;
    if (this.dpr <= 1) return !crawling;
    const floor = Math.min(this.dpr, crawling ? 1 : 1.5);
    if (this.dpr > floor) {
      this.dpr = Math.max(floor, this.dpr - 0.5);
      this.slow = 0;
    }
    return true;
  }

  draw(frame: OrbitFrame): void {
    const { gl, canvas, dpr } = this;
    const w = Math.round(frame.width * dpr);
    const h = Math.round(frame.height * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
      gl.viewport(0, 0, w, h);
    }
    gl.uniform2f(this.at("uSize"), frame.width, frame.height);
    gl.uniform1f(this.at("uDpr"), dpr);
    gl.uniform1f(this.at("uTime"), frame.time);
    gl.uniform2f(this.at("uTilt"), frame.tilt[0], frame.tilt[1]);
    gl.uniform3f(this.at("uAccent"), ...frame.accent);
    gl.uniform4fv(this.at("uBall[0]"), frame.balls.flatMap((b) => [b.x, b.y, b.z, b.r]));
    gl.uniform3fv(this.at("uTint[0]"), frame.balls.flatMap((b) => b.tint));
    gl.uniform1fv(this.at("uPress[0]"), frame.balls.map((b) => b.press));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  /** Frees the GPU once the canvas is really gone (a remount may reuse it). */
  dispose(): void {
    window.setTimeout(() => {
      if (!this.canvas.isConnected) this.gl.getExtension("WEBGL_lose_context")?.loseContext();
    }, 0);
  }
}
