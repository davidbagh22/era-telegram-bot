/** A small live flame in WebGL: noise pulls a teardrop upwards, heat picks the colour. */
export type FlamePalette = readonly [edge: string, mid: string, core: string];

const VERTEX = "attribute vec2 a;varying vec2 v;void main(){v=a;gl_Position=vec4(a,0.,1.);}";

const FRAGMENT = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 v;
uniform float t, size, joy;
uniform vec3 edge, mid, core;
float hash(vec2 p){ p = fract(p * vec2(123.34, 345.45)); p += dot(p, p + 34.345); return fract(p.x * p.y); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1., 0.)), f.x), mix(hash(i + vec2(0., 1.)), hash(i + vec2(1., 1.)), f.x), f.y);
}
float fbm(vec2 p){ float s = 0., a = .5; for (int i = 0; i < 4; i++) { s += a * noise(p); p = p * 2.03 + 7.1; a *= .5; } return s; }
void main(){
  vec2 p = vec2(v.x, v.y * .5 + .5);
  p.y = (p.y - .07) / (.86 * size);
  p.x /= .9 * size;
  float y = clamp(p.y, 0., 1.);
  float slow = fbm(vec2(p.x * 1.1, p.y * 1.3 - t * .95));
  float fast = fbm(vec2(p.x * 2.9 + 9., p.y * 1.7 - t * 1.9));
  float x = p.x + (slow - .47) * 1.15 * y + sin(t * 1.7 - y * 4.) * .09 * y;
  float width = 1.72 * pow(y + .01, .5) * pow(1. - y, 1.15) + .0001;
  float body = 1. - abs(x) / width;
  float heat = body - (fast - .3) * 1.5 * smoothstep(.22, .95, y);
  if (p.y < 0. || p.y > 1.) heat = -1.;
  float a = smoothstep(.0, .2, heat);
  float hot = heat * (1.2 - .8 * y) + joy * .12;
  vec3 c = mix(edge * .75, edge, smoothstep(.0, .18, hot));
  c = mix(c, mid, smoothstep(.14, .42, hot));
  c = mix(c, core, smoothstep(.4, .72, hot));
  c = mix(c, vec3(1., .985, .95), smoothstep(.72, 1.05, hot) * .8);
  float glow = exp(-2.6 * length(vec2(p.x * 1.1, (p.y - .34) * 1.5))) * (.5 + .12 * slow + .25 * joy);
  float spark = 0.;
  for (int i = 0; i < 5; i++) {
    float k = float(i), life = fract(t * (.32 + .07 * k) + k * .37), seed = floor(t * (.32 + .07 * k) + k * .37);
    vec2 s = vec2((hash(vec2(k, seed)) - .5) * 1.1 + sin(life * 6. + k) * .1, .45 + life * .62);
    spark += smoothstep(.035, .0, length(p - s)) * (1. - life);
  }
  vec3 light = mix(edge, mid, .35) * glow + mix(mid, core, .6) * spark;
  float alpha = clamp(max(a, glow + spark), 0., 1.);
  gl_FragColor = vec4(c * a + light * (1. - a), alpha);
}`;

function rgb(hex: string): [number, number, number] {
  const value = parseInt(hex.slice(1), 16);
  return [(value >> 16) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255];
}

export interface FlameRenderer { draw: (seconds: number, joy: number) => void; dispose: () => void }

/** Returns null where WebGL is unavailable: the caller shows the drawn flame instead. */
export function createFlame(canvas: HTMLCanvasElement, palette: FlamePalette, size: number): FlameRenderer | null {
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, powerPreference: "low-power" });
  if (!gl) return null;
  const program = gl.createProgram();
  if (!program) return null;
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const place = gl.getAttribLocation(program, "a");
  gl.enableVertexAttribArray(place);
  gl.vertexAttribPointer(place, 2, gl.FLOAT, false, 0, 0);
  const at = (name: string) => gl.getUniformLocation(program, name);
  (["edge", "mid", "core"] as const).forEach((name, index) => gl.uniform3fv(at(name), rgb(palette[index])));
  gl.uniform1f(at("size"), size);
  const time = at("t");
  const joyAt = at("joy");
  gl.viewport(0, 0, canvas.width, canvas.height);
  return {
    draw(seconds, joy) {
      gl.uniform1f(time, seconds);
      gl.uniform1f(joyAt, joy);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    dispose() { gl.deleteBuffer(buffer); gl.deleteProgram(program); },
  };
}
