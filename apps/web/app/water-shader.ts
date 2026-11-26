// A screen-space ray intersects the sea plane. Each travelling wave contributes
// its slope to a surface normal used for both sky reflection and sun glitter.
export const vertexSource = `
attribute vec2 position;
void main() { gl_Position = vec4(position, 0., 1.); }
`;

export const fragmentSource = `
precision highp float;
uniform vec2 resolution;
uniform float time;
uniform float dive;

vec2 wave(vec2 p, vec2 direction, float frequency, float speed, float slope) {
  direction = normalize(direction);
  float phase = dot(p, direction) * frequency - time * speed;
  return direction * slope * (cos(phase) + 0.19 * cos(2.0 * phase));
}

void main() {
  vec2 uv = gl_FragCoord.xy / resolution;
  vec2 screen = (uv - 0.5) * vec2(resolution.x / resolution.y, 1.0);
  // Twist the sampling rays around the optical axis. The centre travels
  // furthest inward, while distant crests retain the steady sea perspective.
  float core = exp(-4.2 * dot(screen,screen));
  float turn = -2.65 * dive * core;
  screen = mat2(cos(turn),sin(turn),-sin(turn),cos(turn)) * screen;
  screen *= 1.0 - .46 * dive * core;
  vec3 ray = normalize(vec3(screen.x * 0.82, -0.76 + screen.y * 0.63, 1.0 + screen.y * 0.35));
  vec2 p = ray.xz * (-(4.0 - 1.05*dive) / ray.y);
  vec2 flow = p + vec2(0.32*sin(p.y*1.25-time*.14), 0.26*sin(p.x*1.6+time*.18));
  vec2 slope = wave(flow, vec2(.27,1.), 2.7,.58,.085)
             + wave(flow, vec2(-.65,1.), 4.6,.81,.062)
             + wave(flow, vec2(.91,.61), 8.9,1.13,.038);
  vec2 small = flow + .10 * vec2(sin(flow.y*4.6-time*.41),sin(flow.x*5.1+time*.37));
  slope += wave(small,vec2(.19,1.),17.,1.51,.030)
         + wave(small,vec2(-.72,.88),33.,1.94,.025)
         + wave(small,vec2(.61,.9),59.,2.42,.016)
         + wave(small,vec2(-.26,1.),96.,2.87,.009);

  vec3 normal = normalize(vec3(-slope.x,1.,-slope.y));
  vec3 reflected = reflect(ray,normal);
  float sky = smoothstep(.13,.95,reflected.y);
  vec3 sea = mix(vec3(.145,.365,.475),vec3(.028,.165,.265),sky);
  vec3 sun = normalize(vec3(.23 * min(1., resolution.x / resolution.y),.55,1.));
  float alignment = max(dot(sun,reflected),0.);
  float halo = pow(alignment,25.);
  float glitter = pow(alignment,780.);
  vec3 color = sea + vec3(.10,.104,.083)*halo + vec3(.84,.72,.47)*glitter;
  gl_FragColor = vec4(color,1.);
}
`;
