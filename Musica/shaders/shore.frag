#version 460 core
#include <flutter/runtime_effect.glsl>

uniform vec2 extent;
uniform float phase;
uniform float energy;
uniform vec3 lowInk;
uniform vec3 highInk;
uniform vec3 glint;
uniform vec2 focus;
uniform vec2 origin;
uniform float age;
uniform float presence;
out vec4 result;

// World coordinates are horizontal distance, elevation and depth.
// Project a height field towards the viewer instead of scrolling flat bands.
float speck(vec2 sampleAt) {
  vec3 seed = fract(sampleAt.xyx * .1031);
  seed += dot(seed, 33.33 + seed.yzx);
  return fract(seed.z * (seed.x + seed.y));
}

float textureAt(vec2 point) {
  vec2 base = floor(point);
  vec2 f = fract(point);
  vec2 w = f*f*(3. - 2.*f);
  vec2 left = vec2(speck(base), speck(base+vec2(0,1)));
  vec2 right = vec2(speck(base+vec2(1,0)), speck(base+1.));
  vec2 row = mix(left, right, w.x);
  return mix(row.x, row.y, w.y) - .5;
}

float elevation(vec2 plane, float t, vec3 ripple) {
  vec2 primary = vec2(sin(plane.y*.48+t*.85), cos(plane.x*.44+t*.68));
  vec2 secondary = vec2(cos(plane.x*.34-t*.55), sin(plane.y*.31+t*.48));
  vec2 bend = primary * vec2(.62,.58) + secondary * vec2(.38,.42);
  vec2 pos = plane + bend * .567;
  vec2 troughs = pos.y * vec2(.85,1.48) + pos.x * vec2(.24,-.42);
  troughs += t*vec2(1.35,1.85);
  vec2 swell = sin(troughs + vec2(0.,1.1)) * vec2(.52,.28);
  float relief = swell.x + swell.y + .19*cos(pos.x*.72 + pos.y*.64 - t*1.05);
  relief += .34*textureAt(.52*pos + t*vec2(.35,.62));
  if (ripple.z > .001) {
    float distanceToRing = length(plane - ripple.xy) - 4.4*age;
    // The inside of the expanding ring stays raised as the leading
    // edge rolls off. Keep the argument to pow nonnegative on all GPUs.
    float edge = max(0.,distanceToRing*.62);
    float ring = .5 + .5*sin(2.4*distanceToRing);
    relief += exp(-pow(edge,2.)) * (.65+.35*ring) * ripple.z * .66;
  }
  return relief * (.65*(1.+.35*energy));
}

// Increase sample spacing with distance. Interpolate the first crossing
// so foreground crests occlude the water behind them.
float intersectWater(vec3 eye, vec3 ray, float time, vec3 ripple) {
  float travel = 1.2;
  float clearance = 1.;
  for (int sampleIndex = 0; sampleIndex < 20; sampleIndex++) {
    vec3 point = eye + travel*ray;
    float gap = point.y - elevation(point.xz, time, ripple);
    float stride = .36 + .075*travel;
    if (gap < 0.) {
      float part = clearance / max(.0001,clearance-gap);
      return mix(travel-stride,travel,clamp(part,0.,1.));
    }
    clearance = gap;
    travel += stride;
  }
  return clamp(eye.y / max(.05,-ray.y),1.8,22.);
}

vec3 illuminate(vec3 normal, vec3 view, vec2 delta, float surface) {
  vec3 light = normalize(vec3(.82*cos(2.0943951),.56,.82*sin(2.0943951)));
  float diffuse = clamp((dot(normal,light)+.42)/1.42,0.,1.);
  float lit = smoothstep(-.65,.85,surface)*.82 + .32*diffuse;
  vec3 body = mix(lowInk*.42, highInk, lit) * (.28+.92*diffuse);
  float reflection = pow(max(0.,dot(normal,normalize(light+view))),26.);
  float rim = pow(1.-max(0.,dot(normal,view)),3.);
  float highlights = reflection*(.42+.22*energy) + rim*(.24+.08*energy);
  if (presence > 0.) {
    vec3 lamp = normalize(vec3(-1.8*delta.x,.65,.45-1.6*delta.y));
    float shine = pow(max(0.,dot(normal,normalize(lamp+view))),16.);
    highlights += exp(-5.2*dot(delta,delta))*presence*(.45+.95*shine)*.33;
  }
  return (body + glint*highlights) * (.61*(1.+.20*energy));
}

vec3 water(vec2 screen, float offset, float aspect, float horizon) {
  vec2 point = vec2((screen.x-.5)*aspect,screen.y-horizon)/.97;
  point.x -= offset*.85;
  vec3 eye = vec3(3.8*offset,2.176,-2.5);
  float pitch = .43633229; // Camera elevation in radians (25 degrees).
  vec3 ray = normalize(vec3(1.35*point.x,-(1.15*point.y+.22*sin(pitch)),1.18*cos(pitch)));
  float depth = 1./max(.08,origin.y-horizon+.08);
  vec3 ripple = vec3((origin.x-.5)*aspect*depth*2.1,depth*2.6,
                     age <= 2.2 ? exp(-1.95*age) : 0.);
  float time = phase*.25*2.1;
  float travel = intersectWater(eye,ray,time,ripple);
  vec3 point3 = eye + travel*ray;
  vec2 p = point3.xz;
  float h = elevation(p,time,ripple);
  float stepSize = .14+.012*travel;
  vec2 slope = h - vec2(elevation(p+vec2(stepSize,0.),time,ripple),
                        elevation(p+vec2(0.,stepSize),time,ripple));
  slope *= 1.+.25*energy;
  vec3 normal = normalize(vec3(slope.x*1.35,stepSize*1.25,slope.y*1.35));
  vec2 delta = (screen-focus)*vec2(aspect,1.);
  vec3 surface = illuminate(normal,normalize(eye-point3),delta,h);
  vec3 fog = lowInk*.62*exp(-5.5*abs(screen.y-horizon));
  return mix(surface,fog,clamp(1.-exp(-.115*travel),0.,.96));
}

void main() {
  vec2 pixel = FlutterFragCoord().xy;
  vec2 uv = pixel/extent;
  vec2 lean = (focus-.5)*presence*.66*.14;
  float horizon = .42 + .18*lean.y;
  float haze = exp(-7.8*abs(uv.y-horizon))*(.48+.14*energy);
  vec3 color = lowInk * (haze*(.55+.45*smoothstep(0.,horizon+.04,uv.y)));
  float coverage = smoothstep(horizon-.045,horizon+.055,uv.y);
  if (coverage > .001) {
    color = mix(color,water(uv,lean.x,extent.x/extent.y,horizon),coverage);
  }
  color *= mix(.22,1.,smoothstep(0.,.28,uv.y));
  float edge = length((uv-.5)*vec2(1.08,1.));
  color *= smoothstep(-1.12,-.32,-edge);
  vec2 drift = fract(phase*vec2(.13,.09))*vec2(71.,43.);
  float grain = speck(pixel+drift)-.5;
  result = vec4(clamp(color+grain*(2.2/255.),0.,1.),1.);
}
