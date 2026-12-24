#version 460 core
#include <flutter/runtime_effect.glsl>

uniform vec2 extent;
uniform float clock;
uniform float clearing;
uniform vec2 spot;
uniform vec3 press;
out vec4 result;

float seed(vec2 cell) {
  vec3 k = fract(cell.xyx * vec3(.1217,.2731,.1981));
  k += dot(k, k.zxy + 18.41);
  return fract((k.x + k.z) * k.y);
}

// A rounded rectangular mirror. Distances are in logical pixels.
float bevel(vec2 q, vec2 halfSpan) {
  vec2 edge = abs(q) - halfSpan + 2.5;
  return length(max(edge,0.0)) + min(max(edge.x,edge.y),0.0) - 2.5;
}
void main() {
  vec2 pixel = FlutterFragCoord().xy;
  vec2 p = pixel - .5*extent;
  float pitch = clamp(extent.x / 16.6, 29., 61.);
  vec2 tile = floor(p / pitch + .5);
  vec2 center = pitch * tile;
  vec2 q = p - center;
  float a = seed(tile + 37.4);
  float b = seed(tile.yx - 21.7);
  float radius = length(center) / (.5*length(extent) + pitch);
  float delay = .064 + .662*radius + .082*(b-.5);
  float leaving = smoothstep(delay,delay+.204,clearing);
  float opening = smoothstep(.27*radius+.09*a,.29+.27*radius+.09*a,clock);
  float elapsed = press.z - length(center-press.xy)*.00112;
  float turn = smoothstep(0.,.56,elapsed);
  float flutter = sin(turn*3.14159);
  float yaw = cos(turn*3.14159 + 1.54*(1.-opening) + 1.46*leaving);

  // Each mirror pivots about its upright axis. Retain a thin side edge
  // at grazing angles and keep the backing sealed until the reveal.
  float width = max(.025,abs(yaw));
  vec2 span = vec2(width,1.) * (pitch*.461) * (1.-leaving);
  q.y += (1.-opening+leaving)*pitch*.16;
  q.y += q.x * (.055*(a-.5) + .12*flutter);
  float edge = bevel(q,span);
  float mask = (1.-smoothstep(-.8,.36,edge))*opening*(1.-leaving);
  float backing = 1.-smoothstep(.0,.44,leaving);
  float alpha = max(backing,mask);
  vec3 dark = vec3(.067,.055,.086);
  if (mask <= .001) {
    result = vec4(dark*backing,backing);
    return;
  }

  // Project a moving, curved softbox onto the tilted facets. The reflected
  // image is shared across the grid but each tile samples a different angle.
  float h = max(1.,min(extent.x,extent.y));
  float hover = 1.-smoothstep(0.,h*.31,length(center-(spot-.5)*extent));
  vec2 uv = (center + vec2(q.x/width,q.y))/h;
  float t = clock*.88;
  vec2 lens = uv + vec2(.12*cos(t),.086*sin(t*1.27));
  float r = length(lens);
  float angle = 3.7*r - .74*t;
  float arc = dot(lens,vec2(cos(angle),sin(angle)));
  float shift = (a-.5)*3.55 + (b-.5)*1.7 + 1.45*hover + 3.1*flutter;
  float field = 18.*r + 6.2*arc - 2.33*t + shift;
  field += 1.14*sin(uv.x*7.3+uv.y*4.6+t);
  float reflectance = .5+.5*cos(field);
  float sheen = .5+.5*sin(field*1.93 + b*2.6);
  float silver = smoothstep(.11,.99,reflectance)*(.47+.31*sheen+.1*b);
  vec3 pearl = vec3(.936,.946,.944) + .045*cos(vec3(0.,2.1,4.2)+field*2.65+arc*3.);
  vec3 metal = vec3(.117,.11,.15) + pearl*(silver + .085*sheen + .085*hover);

  // A narrow polished bevel catches light on opposing corners.
  float rim = 1.-smoothstep(.0,1.22,abs(edge+1.04));
  float rake = dot(q/pitch,vec2(.72,-1.56));
  metal *= .76+.24*smoothstep(.1,2.4,-edge);
  metal += rim*(.042+.31*abs(rake))*pearl;
  metal += (.29*flutter+.24*leaving)*pearl;
  vec2 fleck = q - pitch*.81*(vec2(b,seed(tile+6.9))-.5);
  float sparkle = smoothstep(.20,1.,sin(clock*4.7+31.*a));
  metal += (1.-smoothstep(.29,1.39,length(fleck)))*sparkle*pearl;
  float grain = seed(floor(pixel))-.5;
  metal += grain*.023;
  float quiet = smoothstep(.42,1.5,length(p/vec2(137.,78.)));
  float contrast = mix(.123,.91,quiet);
  vec3 face = min(vec3(1.),mix(dark,metal,contrast));
  result = vec4(mix(dark,face,mask)*alpha,alpha);
}
