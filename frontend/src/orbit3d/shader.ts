/** One full-canvas pass: five ray-traced spheres, a banded ring around the
 * centre and two orbits with satellites. No 3D library: analytic intersections
 * cost a fraction of a mesh scene and give exact edges at any size.
 *
 * Coordinates are CSS pixels from the canvas centre, y up, z towards the viewer. */
export const VERTEX = `#version 300 es
in vec2 a;
void main() { gl_Position = vec4(a, 0.0, 1.0); }`;

export const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 uSize;      // canvas, CSS px
uniform float uDpr;
uniform float uTime;
uniform vec2 uTilt;      // radians
uniform vec4 uBall[5];   // xyz centre, w radius; 0 is the ЭРА core
uniform vec3 uTint[5];
uniform float uPress[5];
uniform vec3 uAccent;
out vec4 outColor;

const vec3 KEY = normalize(vec3(-0.55, 0.75, 0.62));

float hash(vec3 p) {
  p = fract(p * 0.3183099 + 0.1);
  p *= 17.0;
  return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}
float noise(vec3 p) {
  vec3 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
    mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y),
    f.z);
}
mat3 turn(vec2 t) {
  float cx = cos(t.x), sx = sin(t.x), cy = cos(t.y), sy = sin(t.y);
  return mat3(cy, 0.0, -sy, 0.0, 1.0, 0.0, sy, 0.0, cy)
       * mat3(1.0, 0.0, 0.0, 0.0, cx, sx, 0.0, -sx, cx);
}
// Studio: dark indigo room, a large softbox above, an accent strip from below.
vec3 room(vec3 d) {
  vec3 c = mix(vec3(0.035, 0.03, 0.13), vec3(0.20, 0.19, 0.52), smoothstep(-0.5, 1.0, d.y));
  float box = (1.0 - smoothstep(0.14, 0.34, abs(d.x + 0.38))) * smoothstep(0.50, 0.66, d.y) * (1.0 - smoothstep(0.84, 0.98, d.y)) * smoothstep(-0.5, 0.0, d.z);
  c += vec3(1.0, 0.98, 1.0) * box * 1.5;
  c += uAccent * (1.0 - smoothstep(-0.9, -0.35, d.y)) * 0.75;
  return c;
}
float ballHit(vec3 o, vec3 d, vec4 s) {
  vec3 q = o - s.xyz;
  float b = dot(q, d), h = b * b - dot(q, q) + s.w * s.w;
  if (h < 0.0) return -1.0;
  return -b - sqrt(h);
}
float shadow(vec3 p, int self) {
  float lit = 1.0;
  for (int i = 0; i < 5; i++) {
    if (i == self) continue;
    vec3 q = uBall[i].xyz - p;
    float along = dot(q, KEY);
    if (along <= 0.0) continue;
    float away = length(q - KEY * along);
    lit *= mix(0.45, 1.0, smoothstep(uBall[i].w * 0.75, uBall[i].w * 1.35, away));
  }
  return lit;
}
vec3 body(int i, vec3 n) {
  // Marble that slowly turns with the sphere, so the volume is visible.
  float speed = i == 0 ? 0.32 : 0.16;
  vec3 m = transpose(turn(vec2(0.35, uTime * speed + float(i) * 1.7))) * n;
  // Gas-giant bands bent by slow turbulence: calm enough to read text on.
  float bend = noise(m * 1.6 + float(i) * 7.0) * 2.6 + noise(m * 3.4 + 11.0) * 0.7;
  float bands = 0.5 + 0.5 * sin(m.y * 6.0 + bend * 2.0);
  vec3 deep = uTint[i] * uTint[i] * 0.55;  // squaring keeps the dark bands saturated
  return mix(deep, uTint[i], smoothstep(0.05, 0.95, bands) * 0.85);
}
vec3 shade(int i, vec3 p, vec3 n) {
  vec3 v = vec3(0.0, 0.0, 1.0);
  vec3 r = reflect(-v, n);
  float fresnel = 0.05 + 0.95 * pow(1.0 - max(n.z, 0.0), 4.0);
  float lit = shadow(p, i);
  float wrap = max(0.0, dot(n, KEY) * 0.75 + 0.25);
  vec3 base = body(i, n);
  vec3 c = base * (0.22 + 1.05 * wrap * lit);
  // One bounce: neighbours really appear in the lacquer.
  vec3 env = room(r);
  for (int k = 0; k < 5; k++) {
    if (k == i) continue;
    float t = ballHit(p + n * 0.5, r, uBall[k]);
    if (t > 0.0) {
      vec3 q = p + r * t;
      vec3 m = normalize(q - uBall[k].xyz);
      vec3 seen = uTint[k] * (0.45 + 0.9 * max(0.0, dot(m, KEY)));
      env = mix(env, seen, smoothstep(0.0, 0.45, -dot(m, r)));
    }
  }
  c += env * (fresnel * 0.9 + 0.10);
  // Two highlights: a tight one and a soft bloom around it.
  float s = max(dot(r, KEY), 0.0);
  c += vec3(1.0) * (pow(s, 220.0) * 1.1 + pow(s, 24.0) * 0.16) * lit;
  // Light leaks around the far edge.
  float rim = pow(1.0 - max(n.z, 0.0), 2.6);
  c += mix(uTint[i], uAccent, 0.55) * rim * (0.35 + 0.65 * max(0.0, -n.y));
  return c * (1.0 + 0.35 * uPress[i]);
}
void over(inout vec4 dst, vec3 c, float a) {  // dst is in front
  dst.rgb += (1.0 - dst.a) * c * a;
  dst.a += (1.0 - dst.a) * a;
}
// A flat disc tilted in space, as seen along z: returns distance from centre and depth.
vec2 disc(vec2 p, mat3 m) {
  vec3 n = m * vec3(0.0, 0.0, 1.0);
  float z = -(n.x * p.x + n.y * p.y) / (abs(n.z) < 0.05 ? 0.05 : n.z);
  return vec2(length(vec3(p, z)), z);
}
void orbit(vec2 p, mat3 m, float radius, float speed, float phase, out vec4 col, out float z) {
  vec2 d = disc(p, m);
  float px = max(length(vec2(dFdx(d.x), dFdy(d.x))) * uDpr, 1.0);
  float gap = abs(d.x - radius) / px;
  vec3 q = transpose(m) * vec3(p, d.y);
  float trail = fract((atan(q.y, q.x + 1e-4) - uTime * speed) / 6.28318 + phase);
  float line = (1.0 - smoothstep(0.3, 1.3, gap)) * (0.18 + 0.82 * pow(trail, 5.0) * (1.0 - smoothstep(0.985, 1.0, trail)));
  // The satellite itself rides at the head of its trail.
  float ang = (1.0 - fract(trail + 0.015)) * 6.28318;
  float away = length(vec2((d.x - radius), min(ang, 6.28318 - ang) * radius));
  float halo = exp(-away * 0.42) * 0.9 + (1.0 - smoothstep(1.6, 2.8, away));
  float a = clamp(line + halo, 0.0, 1.0);
  col = vec4(mix(vec3(0.62, 0.60, 1.0), mix(uAccent, vec3(1.0), 0.45), pow(trail, 3.0)), a);
  z = d.y;
}
void main() {
  vec2 p = gl_FragCoord.xy / uDpr - uSize * 0.5;
  mat3 m = turn(uTilt);
  float best = -1e4;
  int id = -1;
  float cover = 0.0;
  for (int i = 0; i < 5; i++) {
    vec2 q = p - uBall[i].xy;
    float d = length(q), r = uBall[i].w;
    float c = clamp((r - d) * uDpr + 0.5, 0.0, 1.0);
    if (c <= 0.0) continue;
    float z = uBall[i].z + sqrt(max(r * r - d * d, 0.0));
    if (z > best) { best = z; id = i; cover = c; }
  }
  float span = min(uSize.x, uSize.y);
  vec4 a, b; float az, bz;
  orbit(p, m * turn(vec2(1.02, 0.30)), span * 0.405, 0.55, 0.0, a, az);
  orbit(p, m * turn(vec2(-0.86, -0.42)), span * 0.335, -0.42, 0.4, b, bz);
  // Saturn-like ring of the core.
  float core = uBall[0].w;
  vec2 s = disc(p - uBall[0].xy, m * turn(vec2(1.18, -0.34)));
  float band = s.x / core;
  float ring = smoothstep(1.30, 1.36, band) * (1.0 - smoothstep(1.84, 1.92, band));
  if (ring > 0.0) ring *= 0.35 + 0.65 * noise(vec3(band * 26.0, 0.0, 3.0));
  ring *= 1.0 - 0.75 * smoothstep(1.56, 1.58, band) * (1.0 - smoothstep(1.62, 1.64, band));
  vec3 ringCol = mix(uAccent, vec3(1.0), 0.55) * (0.55 + 0.45 * smoothstep(-core, core, p.y - uBall[0].y));
  float ringZ = s.y + uBall[0].z;

  vec4 o = vec4(0.0);
  if (ringZ > best) over(o, ringCol, ring * 0.9);
  if (az > best) over(o, a.rgb, a.a);
  if (bz > best) over(o, b.rgb, b.a);
  if (id >= 0) {
    vec4 ball = uBall[id];
    vec2 q = (p - ball.xy) / ball.w;
    float l = length(q);
    if (l > 0.999) q *= 0.999 / l;
    vec3 n = vec3(q, sqrt(max(1.0 - dot(q, q), 0.0)));
    vec3 c = shade(id, ball.xyz + n * ball.w, n);
    c = c / (1.0 + 0.22 * c);           // keep highlights from clipping flat
    over(o, pow(c, vec3(0.92)), cover);
  }
  if (ringZ <= best) over(o, ringCol, ring * 0.9);
  if (az <= best) over(o, a.rgb, a.a);
  if (bz <= best) over(o, b.rgb, b.a);
  // Glow in the air behind everything.
  vec3 air = vec3(0.0);
  for (int i = 0; i < 5; i++) {
    float d = max(length(p - uBall[i].xy) - uBall[i].w, 0.0);
    air += (i == 0 ? uAccent * 0.55 : uTint[i] * 0.26) * exp(-d / (i == 0 ? 22.0 : 14.0));
  }
  vec2 e = 1.0 - smoothstep(vec2(0.40), vec2(0.5), abs(p) / uSize);
  air *= e.x * e.y;
  float aa = clamp(max(air.r, max(air.g, air.b)), 0.0, 1.0);
  if (aa > 0.0) over(o, air / aa, aa);
  // Hide banding in the dark glow.
  o.rgb += (hash(vec3(gl_FragCoord.xy, 1.0)) - 0.5) / 255.0 * o.a;
  outColor = o;
}`;
