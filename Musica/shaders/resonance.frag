#version 460 core
#include <flutter/runtime_effect.glsl>

// Rising arches in the expanded player. All distances are in screen heights.
uniform vec2 uResolution;
uniform float uTime;
uniform float uBreath;
uniform vec3 uDeepColor;
uniform vec3 uMidColor;
uniform vec3 uCrestColor;
uniform vec2 uCursor;
uniform vec2 uTapPos;
uniform float uLift;
uniform float uTravel;
uniform vec2 uCursorDrag;
uniform float uHover;

out vec4 fragColor;

// Anchor the grain to screen pixels, independent of playback time and amplitude.
float grainAt(vec2 p) {
  vec2 q = fract(p * vec2(0.16532, 0.17369));
  q += dot(q, q.yx + 19.19);
  return fract((q.x + q.y) * q.x) - 0.5;
}

float bell(float x) {
  return exp(-x * x);
}

// A pale leading edge, saturated shoulder and a wider, warmer interior.
// Vary the grain most at the boundary where the light meets the dark surface.
vec3 ribbon(float depth, float span, float grain) {
  float edge = min(depth, span - depth);
  float front = smoothstep(-0.06, 0.058, depth + 0.047 * grain);
  float back = smoothstep(-0.065, 0.065, span + 0.15 - depth + 0.048 * grain);
  float shoulder = smoothstep(0.033, 0.109, edge + 0.032 * grain);
  float heart = smoothstep(0.096, 0.157, edge + 0.016 * grain);
  vec3 rim = uDeepColor * 0.573;
  vec3 light = mix(uMidColor, uCrestColor, heart * 0.96) * 0.568;
  return mix(rim, light, shoulder) * (front * back);
}

vec3 arch(vec2 p, float phase, float grain, float falloff) {
  // Keep the eight-second orbit, with a new front every four seconds.
  float radius = 0.04 + 1.34 * pow(phase, 0.94);
  float drift = 0.029 * sin(phase * 6.2831853);
  float d = length(vec2((p.x - drift) * 0.685, p.y)) - radius;
  float energy = smoothstep(0.235, 0.43, radius)
                 * (1.0 - smoothstep(0.45, 0.80, radius));
  float young = 1.0 - smoothstep(0.22, 0.44, radius);

  // As the wave ages its bright shoulder dissolves into a diffuse grey arch.
  float slope = smoothstep(0.62, 0.95, p.y) * (1.0 - young)
                * (1.0 - smoothstep(0.23, 0.79, abs(p.x)));
  float haze = bell((d - 0.044 * young + 0.022 * slope) / (0.135 + 0.038 * young - 0.010 * slope));
  vec3 shade = mix(uDeepColor * 0.321, uMidColor * 0.54, 0.16);
  vec3 tint = uDeepColor * 0.056 + uMidColor * 0.496;
  float inner = (1.0 - smoothstep(0.31, 0.73, radius))
                * smoothstep(0.54, 0.89, haze + grain * 0.095);
  vec3 diffuse = mix(shade, tint, inner);
  diffuse *= min(1.0, haze * (1.14 + grain * 0.56 * (1.0 - inner)))
             * (1.0 + grain * 0.10 * (1.0 - inner));

  // Exchange the two fronts smoothly as the phase wraps, even mid-press.
  float life = smoothstep(0.0, 0.108, phase) * (1.0 - smoothstep(0.625, 0.768, phase));
  vec3 bright = ribbon(0.239 - d, 0.506 + 0.07 * p.x, grain);
  return mix(diffuse, bright * falloff, energy) * life;
}

void main() {
  vec2 pixel = FlutterFragCoord().xy;
  vec2 uv = pixel / uResolution;
  float aspect = clamp(uResolution.x / max(1.0, uResolution.y), 1.0, 2.3);
  vec2 metric = vec2(aspect, 1.0);
  vec2 delta = (uv - uCursor) * metric;
  float hover = uHover * exp(-14.0 * dot(delta, delta));
  vec2 point = uv - (delta * 0.13 / metric + uCursorDrag * 0.8) * hover;
  vec2 p = vec2((point.x - 0.5) * aspect, 1.12 - point.y);

  float grain = grainAt(floor(pixel));
  float cycle = fract(uTime * 0.125);
  float fade = pow(abs(point.y * 2.0 - 1.0), 2.15);
  float falloff = 1.0 - 0.245 * fade;
  vec3 light = arch(p, cycle, grain, falloff) +
               arch(p, fract(cycle + 0.5), grain, falloff);

  // Audio changes the clock in Dart. It never displaces a surface or the grain.
  float atmosphere = smoothstep(0.0, 0.95, 0.5 + 0.5 * cos(6.2831853 * (cycle * 2.0 - 0.54)));
  float mist = bell((length(p * vec2(0.68, 1.0)) - 0.69) / 0.20);
  vec3 sky = vec3(0.014, 0.014, 0.017) + vec3(0.029, 0.033, 0.04)
      * atmosphere * (0.79 + 1.1 * mist);
  vec3 lit = light * (1.0 + 0.076 * uBreath + 0.09 * hover);
  vec3 color = max(sky, lit);
  if (uLift > 0.0) {
    // Spread a highlight along the existing arches. Only their light above
    // the sky level responds, so the gaps, contours and phase stay intact.
    vec2 offset = (uv - uTapPos) * metric;
    float reach = 0.82 * smoothstep(0.18, 2.12, uTravel);
    float gleam = bell((abs(offset.x) - reach) / 0.32);
    float gain = uLift * (0.05 + 0.28 * gleam * bell(offset.y * 1.35));
    color += max(lit - sky, vec3(0.0)) * gain;
  }
  color += hover * 0.031 * uCrestColor + grain * (0.004 + 0.011 * atmosphere);
  fragColor = vec4(clamp(color, 0.0, 1.0), 1.0);
}
